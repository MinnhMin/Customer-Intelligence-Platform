"""S2-ANL-05 (Bonus): K-Means clustering experiment on the Customer Feature Dataset.

This is an EXPLORATORY experiment. It never replaces the six official rule-based segments,
the Score Formula, the Customer Score Dataset, the Insight API or the Dashboard. It reads
eligible feature rows, clusters them in an unsupervised way, and compares the clusters with
the rule-based segment each customer already has -- so the business can decide whether
K-Means is worth using for persona discovery or rule refinement.

Everything here is PURE (no file IO, no network) so it can be unit-tested directly; the file
IO + lineage wiring lives in ``pipelines/sprint2_kmeans.py``. numpy is the only heavy
dependency and is imported at module load, so import this module lazily.

Design choices (documented in docs/sprint2/minh/kmeans_experiment.md):

* Anti-leakage: only ``days_since_last_booking``, ``booking_count`` and ``total_revenue``
  feed the model. ``customer_id``, PII, ``segment``/``rule_id``/``rule_version``,
  ``customer_score`` and the R/F/M component scores are NEVER used as input features.
  ``avg_spending`` is deliberately excluded: it is ``total_revenue / booking_count`` in
  spirit, so it would duplicate revenue+frequency signal.
* Null recency: a customer with no valid booking has ``days_since_last_booking = null`` --
  a valid state, not an error. We keep it with a documented, deterministic rule: add a
  booking-presence indicator and impute the null recency to ``NO_BOOKING_RECENCY_DAYS``
  (a "maximally stale" sentinel). No customer is silently dropped.
* Skewed magnitudes: ``log1p`` on recency/frequency/revenue, then per-feature z-score
  standardisation (StandardScaler semantics) before K-Means.
* Determinism: fixed ``RANDOM_STATE``, ``N_INIT`` restarts, k-means++ init drawn from one
  seeded RandomState, and canonical cluster labels ordered by centroid business profile.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

import numpy as np

EXPERIMENT_VERSION = "s2-kmeans-v1"

# --- fixed, versioned experiment configuration ---------------------------------------
DEFAULT_K_MIN = 2
DEFAULT_K_MAX = 8
RANDOM_STATE = 42
N_INIT = 10
MAX_ITER = 300
TOL = 1e-8
# Feature order is part of the experiment version; changing it must bump EXPERIMENT_VERSION.
FEATURE_NAMES = ("has_booking", "log_recency", "log_frequency", "log_revenue")
# Null recency (no valid booking) is imputed to this many days -- "maximally stale". The
# booking-presence indicator carries the categorical signal; this only sets the magnitude.
NO_BOOKING_RECENCY_DAYS = 3650
# A cluster is flagged "too small" (hard to read as a persona) below this fraction of n.
SMALL_CLUSTER_FRACTION = 0.05
# Silhouette below this is flagged as weak separation (advisory, not a hard failure).
WEAK_SILHOUETTE = 0.25
# Bound the pairwise-distance working set to avoid allocating an n x n x feature tensor.
SILHOUETTE_BATCH_SIZE = 128

OFFICIAL_SEGMENTS = (
    "VIP",
    "High Value",
    "Potential",
    "New Customer",
    "Inactive",
    "Churn Risk",
)
_UNSEGMENTED_KEY = "(no score row)"


class KMeansExperimentError(ValueError):
    """Raised when the feature input cannot be turned into a valid clustering matrix."""


# --- preprocessing -------------------------------------------------------------------


@dataclass
class PreprocessResult:
    customer_ids: list[int]
    matrix: np.ndarray  # standardised feature matrix, shape (n, len(FEATURE_NAMES))
    recency_imputed: np.ndarray  # raw recency in days (nulls imputed), for cluster profiles
    booking_count: np.ndarray
    total_revenue: np.ndarray
    has_booking: np.ndarray
    scaler_mean: list[float]
    scaler_std: list[float]
    imputed_recency_count: int


def _positive_int(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise KMeansExperimentError(f"customer_id must be a positive integer, got {value!r}.")
    return value


def _validate_booking_count(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise KMeansExperimentError(f"booking_count must be a non-negative integer, got {value!r}.")
    return value


def _validate_recency(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise KMeansExperimentError(
            f"days_since_last_booking must be a non-negative integer or null, got {value!r}."
        )
    return value


def _validate_revenue(value) -> float:
    if value is None or value == "":
        raise KMeansExperimentError("total_revenue is required and must be a decimal number.")
    try:
        revenue = Decimal(str(value))
    except InvalidOperation as exc:
        raise KMeansExperimentError(f"total_revenue could not be parsed as a decimal: {value!r}.") from exc
    if not revenue.is_finite():
        raise KMeansExperimentError(f"total_revenue must be finite (no NaN/Infinity), got {value!r}.")
    if revenue < 0:
        raise KMeansExperimentError(f"total_revenue must be non-negative, got {value!r}.")
    revenue_float = float(revenue)
    # A Decimal can be finite yet overflow float64 (e.g. Decimal("1e9999") -> inf), which would
    # poison log1p/standardisation with inf/NaN. Reject after the cast; never cap or zero it.
    if not np.isfinite(revenue_float):
        raise KMeansExperimentError(
            f"total_revenue overflows float64 (becomes non-finite), got {value!r}."
        )
    return revenue_float


def preprocess(feature_rows: list[dict], eligible_customer_ids: list[int]) -> PreprocessResult:
    """Revalidate and vectorise the eligible feature rows into a standardised matrix.

    Only rows whose ``customer_id`` is in ``eligible_customer_ids`` (S2-DATA-01) are used.
    Rejects wrong types, NaN/Infinity, negative revenue and duplicate ids -- the experiment
    must not quietly consume malformed input. Never mutates the input rows.
    """
    eligible_sorted = sorted({_positive_int(cid) for cid in eligible_customer_ids})
    if not eligible_sorted:
        raise KMeansExperimentError("No eligible customers to cluster.")
    eligible_ids = set(eligible_sorted)

    rows_by_id: dict[int, dict] = {}
    for row in feature_rows:
        raw_id = row.get("customer_id")
        try:
            customer_id = _positive_int(raw_id)
        except KMeansExperimentError:
            # Non-eligible malformed ids in the wider dataset are ignored here; eligibility
            # is the S2-DATA-01 gate. An eligible id that is malformed is caught below.
            continue
        if customer_id not in eligible_ids:
            continue
        if customer_id in rows_by_id:
            raise KMeansExperimentError(f"Duplicate customer_id {customer_id} in the Feature Dataset.")
        rows_by_id[customer_id] = row

    customer_ids: list[int] = []
    has_booking: list[float] = []
    log_recency: list[float] = []
    log_frequency: list[float] = []
    log_revenue: list[float] = []
    recency_imputed: list[float] = []
    booking_raw: list[float] = []
    revenue_raw: list[float] = []
    imputed_recency_count = 0

    for customer_id in eligible_sorted:
        row = rows_by_id.get(customer_id)
        if row is None:
            raise KMeansExperimentError(
                f"Eligible customer_id {customer_id} is missing from the Feature Dataset."
            )
        booking_count = _validate_booking_count(row.get("booking_count"))
        recency = _validate_recency(row.get("days_since_last_booking"))
        revenue = _validate_revenue(row.get("total_revenue"))

        booked = recency is not None
        if not booked:
            imputed_recency_count += 1
        recency_value = float(recency) if booked else float(NO_BOOKING_RECENCY_DAYS)

        customer_ids.append(customer_id)
        has_booking.append(1.0 if booked else 0.0)
        recency_imputed.append(recency_value)
        booking_raw.append(float(booking_count))
        revenue_raw.append(revenue)
        log_recency.append(float(np.log1p(recency_value)))
        log_frequency.append(float(np.log1p(booking_count)))
        log_revenue.append(float(np.log1p(revenue)))

    raw = np.column_stack([has_booking, log_recency, log_frequency, log_revenue]).astype(float)
    mean = raw.mean(axis=0)
    std = raw.std(axis=0)
    # A constant feature (std == 0, e.g. every eligible customer has a booking) is centred to
    # 0 with std forced to 1 so it contributes nothing rather than dividing by zero.
    safe_std = np.where(std == 0, 1.0, std)
    matrix = (raw - mean) / safe_std

    return PreprocessResult(
        customer_ids=customer_ids,
        matrix=matrix,
        recency_imputed=np.asarray(recency_imputed),
        booking_count=np.asarray(booking_raw),
        total_revenue=np.asarray(revenue_raw),
        has_booking=np.asarray(has_booking),
        scaler_mean=[float(v) for v in mean],
        scaler_std=[float(v) for v in safe_std],
        imputed_recency_count=imputed_recency_count,
    )


# --- K-Means (Lloyd + k-means++), numpy only -----------------------------------------


def _pairwise_sq_dist(matrix: np.ndarray, centers: np.ndarray) -> np.ndarray:
    """Squared euclidean distance from every point to every centre, shape (n, k)."""
    diff = matrix[:, None, :] - centers[None, :, :]
    return np.einsum("nkf,nkf->nk", diff, diff)


def _kmeans_plusplus(matrix: np.ndarray, k: int, rng: np.random.RandomState) -> np.ndarray:
    n = matrix.shape[0]
    first = rng.randint(n)
    centers = [matrix[first].copy()]
    closest_sq = ((matrix - centers[0]) ** 2).sum(axis=1)
    for _ in range(1, k):
        total = float(closest_sq.sum())
        if total <= 0:
            # All remaining points coincide with existing centres; pick deterministically.
            idx = int(np.argmax(closest_sq))
        else:
            threshold = rng.random_sample() * total
            idx = int(np.searchsorted(np.cumsum(closest_sq), threshold))
            idx = min(idx, n - 1)
        centers.append(matrix[idx].copy())
        closest_sq = np.minimum(closest_sq, ((matrix - matrix[idx]) ** 2).sum(axis=1))
    return np.asarray(centers)


def _lloyd(matrix: np.ndarray, centers: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    centers = centers.copy()
    for _ in range(MAX_ITER):
        distances = _pairwise_sq_dist(matrix, centers)
        labels = distances.argmin(axis=1)
        new_centers = centers.copy()
        for j in range(centers.shape[0]):
            members = matrix[labels == j]
            if members.shape[0] == 0:
                # Re-seed an emptied cluster to the point worst-served by its centre.
                far = int(distances.min(axis=1).argmax())
                new_centers[j] = matrix[far]
            else:
                new_centers[j] = members.mean(axis=0)
        shift = float(((new_centers - centers) ** 2).sum())
        centers = new_centers
        if shift <= TOL:
            break
    distances = _pairwise_sq_dist(matrix, centers)
    labels = distances.argmin(axis=1)
    inertia = float(distances.min(axis=1).sum())
    return labels, centers, inertia


def fit_kmeans(
    matrix: np.ndarray, k: int, *, random_state: int = RANDOM_STATE, n_init: int = N_INIT
) -> tuple[np.ndarray, np.ndarray, float]:
    """Deterministic K-Means: best of ``n_init`` k-means++ restarts by inertia."""
    n = matrix.shape[0]
    if not isinstance(k, int) or isinstance(k, bool) or k < 2:
        raise KMeansExperimentError(f"k must be an integer >= 2, got {k!r}.")
    if k >= n:
        raise KMeansExperimentError(f"k ({k}) must be smaller than the number of customers ({n}).")

    rng = np.random.RandomState(random_state)
    best: tuple[np.ndarray, np.ndarray, float] | None = None
    for _ in range(n_init):
        labels, centers, inertia = _lloyd(matrix, _kmeans_plusplus(matrix, k, rng))
        if best is None or inertia < best[2]:
            best = (labels, centers, inertia)
    assert best is not None
    return best


def silhouette_score(
    matrix: np.ndarray, labels: np.ndarray, *, batch_size: int = SILHOUETTE_BATCH_SIZE
) -> float | None:
    """Mean silhouette over all points, or None when fewer than 2 clusters are present.

    Singleton clusters contribute 0 (sklearn convention) instead of being undefined.
    """
    unique = np.unique(labels)
    if unique.shape[0] < 2:
        return None
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise KMeansExperimentError(f"batch_size must be a positive integer, got {batch_size!r}.")
    n = matrix.shape[0]
    scores = np.zeros(n)
    for start in range(0, n, batch_size):
        stop = min(start + batch_size, n)
        diff = matrix[start:stop, None, :] - matrix[None, :, :]
        distances = np.sqrt(np.einsum("bnf,bnf->bn", diff, diff))
        for offset, i in enumerate(range(start, stop)):
            own = labels == labels[i]
            own_others = own.copy()
            own_others[i] = False
            if not own_others.any():
                continue
            a = distances[offset, own_others].mean()
            b = min(distances[offset, labels == label].mean() for label in unique if label != labels[i])
            scores[i] = (b - a) / max(a, b) if max(a, b) > 0 else 0.0
    return float(scores.mean())


# --- canonical labelling -------------------------------------------------------------


def canonicalize(
    labels: np.ndarray,
    recency: np.ndarray,
    booking_count: np.ndarray,
    total_revenue: np.ndarray,
) -> np.ndarray:
    """Relabel clusters 0..k-1 by a deterministic business profile order.

    Order key per cluster: higher mean revenue first, then higher mean frequency, then more
    recent (lower recency). This makes cluster ids stable for the same input/config, so the
    label "cluster 0" always means the same profile -- not an arbitrary K-Means index.
    """
    profiles = []
    for label in np.unique(labels):
        member = labels == label
        profiles.append((
            label,
            (
                -float(total_revenue[member].mean()),
                -float(booking_count[member].mean()),
                float(recency[member].mean()),
            ),
        ))
    order = sorted(profiles, key=lambda item: item[1])
    remap = {int(old): new for new, (old, _key) in enumerate(order)}
    return np.asarray([remap[int(label)] for label in labels])


# --- per-K evaluation and recommendation ---------------------------------------------


def _cluster_sizes(labels: np.ndarray, k: int) -> dict[str, int]:
    counts = {str(cluster): 0 for cluster in range(k)}
    for label in labels:
        counts[str(int(label))] += 1
    return counts


def evaluate_k_range(
    pre: PreprocessResult,
    *,
    k_min: int = DEFAULT_K_MIN,
    k_max: int = DEFAULT_K_MAX,
    random_state: int = RANDOM_STATE,
    n_init: int = N_INIT,
) -> tuple[list[dict], dict[int, np.ndarray]]:
    """Fit every valid K and return (metrics per K, canonical labels per K)."""
    if k_min < 2:
        raise KMeansExperimentError(f"k_min must be >= 2, got {k_min}.")
    if k_max < k_min:
        raise KMeansExperimentError(f"k_max ({k_max}) must be >= k_min ({k_min}).")

    n = len(pre.customer_ids)
    valid_ks = [k for k in range(k_min, k_max + 1) if k < n]
    if not valid_ks:
        raise KMeansExperimentError(
            f"No valid K in range [{k_min}, {k_max}] for {n} customers (need k < n)."
        )

    small_threshold = max(1, int(np.ceil(SMALL_CLUSTER_FRACTION * n)))
    metrics: list[dict] = []
    labels_by_k: dict[int, np.ndarray] = {}
    for k in valid_ks:
        labels, _centers, inertia = fit_kmeans(pre.matrix, k, random_state=random_state, n_init=n_init)
        labels = canonicalize(labels, pre.recency_imputed, pre.booking_count, pre.total_revenue)
        if len(np.unique(labels)) != k:
            continue
        labels_by_k[k] = labels
        sizes = _cluster_sizes(labels, k)
        small = sorted(int(c) for c, size in sizes.items() if size < small_threshold)
        metrics.append({
            "k": k,
            "inertia": round(inertia, 6),
            "silhouette": (
                round(sil, 6) if (sil := silhouette_score(pre.matrix, labels)) is not None else None
            ),
            "cluster_sizes": sizes,
            "small_clusters": small,
            "n_customers": n,
            "small_cluster_threshold": small_threshold,
        })
    if not metrics:
        raise KMeansExperimentError("No K in range produced the requested number of non-empty clusters.")
    return metrics, labels_by_k


def select_recommended_k(metrics: list[dict]) -> tuple[int, str]:
    """Pick K by highest silhouette, preferring K with no too-small cluster; ties -> smaller K."""
    scored = [m for m in metrics if m["silhouette"] is not None]
    if not scored:
        fallback = min(metrics, key=lambda m: m["k"])
        return fallback["k"], "Không tính được silhouette cho K nào; chọn K nhỏ nhất làm mặc định."

    no_small = [m for m in scored if not m["small_clusters"]]
    pool = no_small or scored
    best = max(pool, key=lambda m: (m["silhouette"], -m["k"]))
    if no_small:
        reason = (
            f"K={best['k']} có silhouette cao nhất ({best['silhouette']}) trong nhóm không có "
            "cluster quá nhỏ; ưu tiên K nhỏ hơn khi hòa."
        )
    else:
        reason = (
            f"K={best['k']} có silhouette cao nhất ({best['silhouette']}); mọi K đều có ít nhất "
            "một cluster nhỏ nên chấp nhận đánh đổi, ưu tiên K nhỏ hơn khi hòa."
        )
    return best["k"], reason


# --- cluster profiles and cluster x segment cross-tab --------------------------------


def _stats(values: np.ndarray) -> dict[str, float]:
    return {"mean": round(float(values.mean()), 4), "median": round(float(np.median(values)), 4)}


def cluster_profiles(pre: PreprocessResult, labels: np.ndarray, k: int) -> list[dict]:
    profiles = []
    for cluster in range(k):
        member = labels == cluster
        count = int(member.sum())
        profiles.append({
            "cluster_id": cluster,
            "count": count,
            "share_with_booking": round(float(pre.has_booking[member].mean()), 4) if count else 0.0,
            "recency_days": _stats(pre.recency_imputed[member]) if count else {"mean": 0.0, "median": 0.0},
            "booking_count": _stats(pre.booking_count[member]) if count else {"mean": 0.0, "median": 0.0},
            "total_revenue": _stats(pre.total_revenue[member]) if count else {"mean": 0.0, "median": 0.0},
        })
    return profiles


def crosstab(
    customer_ids: list[int],
    labels: np.ndarray,
    segment_by_customer: dict[int, str],
    k: int,
) -> tuple[dict[str, dict[str, int]], dict[str, dict[str, float]]]:
    """cluster_id -> {segment -> count} and cluster_id -> {segment -> share}.

    The six official segments are always present as keys (count 0 is valid). Eligible
    customers with no row in the score dataset snapshot fall under ``(no score row)`` and are
    only shown when non-zero -- clusters are still compared only against real segments.
    """
    seen_unsegmented = any(segment_by_customer.get(cid) not in OFFICIAL_SEGMENTS for cid in customer_ids)
    columns = list(OFFICIAL_SEGMENTS) + ([_UNSEGMENTED_KEY] if seen_unsegmented else [])

    table = {str(cluster): {segment: 0 for segment in columns} for cluster in range(k)}
    for customer_id, label in zip(customer_ids, labels):
        segment = segment_by_customer.get(customer_id)
        column = segment if segment in OFFICIAL_SEGMENTS else _UNSEGMENTED_KEY
        table[str(int(label))][column] += 1

    shares: dict[str, dict[str, float]] = {}
    for cluster, row in table.items():
        total = sum(row.values())
        shares[cluster] = {
            segment: (round(count / total, 4) if total else 0.0) for segment, count in row.items()
        }
    return table, shares


# --- experiment orchestration --------------------------------------------------------


@dataclass
class ExperimentResult:
    assignments: list[dict] = field(default_factory=list)
    report: dict = field(default_factory=dict)


def _reproducibility_checksum(config: dict, assignments: list[dict], recommended_k: int) -> str:
    payload = json.dumps(
        {
            "config": config,
            "recommended_k": recommended_k,
            "assignments": sorted((a["customer_id"], a["cluster_id"]) for a in assignments),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _warnings(metrics: list[dict], recommended_k: int, pre: PreprocessResult) -> list[str]:
    warnings: list[str] = [
        "K-Means là công cụ khám phá không giám sát: cluster không có nhãn business sẵn; "
        "cluster_id chỉ là nhóm hình học đã canonical-hóa, không phải segment chính thức.",
    ]
    if pre.imputed_recency_count:
        warnings.append(
            f"{pre.imputed_recency_count} khách không có booking hợp lệ: recency null được impute "
            f"về {NO_BOOKING_RECENCY_DAYS} ngày và gắn cờ has_booking=0 (không loại khỏi cluster)."
        )
    recommended = next(m for m in metrics if m["k"] == recommended_k)
    if recommended["small_clusters"]:
        warnings.append(
            f"K={recommended_k}: cluster {recommended['small_clusters']} nhỏ hơn ngưỡng "
            f"{recommended['small_cluster_threshold']} khách nên khó diễn giải thành persona ổn định."
        )
    sil = recommended["silhouette"]
    if sil is not None and sil < WEAK_SILHOUETTE:
        warnings.append(
            f"Silhouette của K khuyến nghị ({sil}) thấp (<{WEAK_SILHOUETTE}): các cluster tách nhau "
            "yếu, chỉ nên coi là gợi ý khám phá."
        )
    return warnings


def build_experiment(
    feature_rows: list[dict],
    eligible_customer_ids: list[int],
    segment_by_customer: dict[int, str],
    *,
    source_run_id: str,
    score_dataset_run_id: str,
    as_of_date: str,
    data_version: str | None,
    k_min: int = DEFAULT_K_MIN,
    k_max: int = DEFAULT_K_MAX,
    random_state: int = RANDOM_STATE,
    n_init: int = N_INIT,
) -> ExperimentResult:
    """Run the full K-Means experiment and return per-customer assignments + a report dict.

    ``segment_by_customer`` maps customer_id -> rule-based segment from the SAME score dataset
    snapshot (used only after clustering, for the comparison table -- never as an input
    feature).
    """
    pre = preprocess(feature_rows, eligible_customer_ids)
    metrics, labels_by_k = evaluate_k_range(
        pre, k_min=k_min, k_max=k_max, random_state=random_state, n_init=n_init
    )
    recommended_k, recommended_reason = select_recommended_k(metrics)
    recommended_labels = labels_by_k[recommended_k]

    assignments = [
        {
            "customer_id": customer_id,
            "cluster_id": int(label),
            "source_run_id": source_run_id,
            "score_dataset_run_id": score_dataset_run_id,
            "as_of_date": as_of_date,
            "experiment_version": EXPERIMENT_VERSION,
        }
        for customer_id, label in zip(pre.customer_ids, recommended_labels)
    ]

    config = {
        "experiment_version": EXPERIMENT_VERSION,
        "random_state": random_state,
        "n_init": n_init,
        "max_iter": MAX_ITER,
        "tol": TOL,
        "k_min": k_min,
        "k_max": k_max,
        "feature_names": list(FEATURE_NAMES),
        "excluded_features": ["customer_id", "PII", "segment", "rule_id", "rule_version",
                              "customer_score", "recency_score", "frequency_score",
                              "monetary_score", "avg_spending"],
        "no_booking_recency_days": NO_BOOKING_RECENCY_DAYS,
        "small_cluster_fraction": SMALL_CLUSTER_FRACTION,
        "silhouette_batch_size": SILHOUETTE_BATCH_SIZE,
        "log_transform": "log1p(recency_imputed), log1p(booking_count), log1p(total_revenue)",
        "scaling": "z-score per feature (StandardScaler semantics)",
    }

    def _comparison(k: int) -> dict:
        labels = labels_by_k[k]
        table, shares = crosstab(pre.customer_ids, labels, segment_by_customer, k)
        return {
            "k": k,
            "cluster_profiles": cluster_profiles(pre, labels, k),
            "cluster_x_segment": table,
            "segment_share_within_cluster": shares,
        }

    comparisons = {"recommended": _comparison(recommended_k)}
    # Report K=6 separately for a like-for-like look next to the six rule-based segments
    # (NOT an accuracy claim; K-Means has no ground-truth labels).
    if 6 in labels_by_k and 6 != recommended_k:
        comparisons["k6"] = _comparison(6)

    report = {
        "experiment_version": EXPERIMENT_VERSION,
        "source_run_id": source_run_id,
        "score_dataset_run_id": score_dataset_run_id,
        "as_of_date": as_of_date,
        "data_version": data_version,
        "n_customers": len(pre.customer_ids),
        "imputed_recency_count": pre.imputed_recency_count,
        "config": config,
        "scaler": {"mean": pre.scaler_mean, "std": pre.scaler_std},
        "metrics_per_k": metrics,
        "recommended_k": recommended_k,
        "recommended_reason": recommended_reason,
        "comparison": comparisons,
        "warnings": _warnings(metrics, recommended_k, pre),
        "reproducibility_checksum": _reproducibility_checksum(config, assignments, recommended_k),
    }
    return ExperimentResult(assignments=assignments, report=report)
