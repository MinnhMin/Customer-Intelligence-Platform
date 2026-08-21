"""RFM calculator for S1-ANL-04 (bonus, ahead of Sprint 2).

    $env:PYTHONPATH = "src"
    python docs/sprint1/minh/verification/rfm_calculator.py
    Remove-Item Env:PYTHONPATH

Writes verification/rfm_feature_dataset_sample.json and prints the distribution
tables for docs/sprint1/minh/rfm_distribution_summary.md.

Reads the Sprint 1 pipeline output only; the scoring below is plain Python and
depends on nothing in src/.
"""

import json
import shutil
import tempfile
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

import httpx

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.admission import SourceMode
from customer_intelligence.pipelines.sprint1 import run_sprint1

HERE = Path(__file__).parent
AS_OF = date(2026, 7, 23)
CASE_DIRS = sorted(HERE.glob("case-??"))


class ScoreBand(NamedTuple):
    score: int
    bound: int | Decimal


# rfm_feature_specification.md section 2.2: one table per metric, ordered best
# score first. Thresholds live here rather than inside the calc_* functions so
# that a Lead-approved change touches data, not logic.

# Section 2.2 A -- bound is the inclusive maximum age in days; fewer days is better.
_RECENCY_BANDS = (
    ScoreBand(5, 30),
    ScoreBand(4, 90),
    ScoreBand(3, 180),
    ScoreBand(2, 365),
)

# Section 2.2 B -- bound is the inclusive minimum booking count.
_FREQUENCY_BANDS = (
    ScoreBand(5, 6),
    ScoreBand(4, 4),
    ScoreBand(3, 2),
    ScoreBand(2, 1),
)

# Section 2.2 C -- bound is an exclusive minimum in USD, so a customer sitting
# exactly on 50.00 scores 2 and only 50.01 upwards scores 3.
_MONETARY_BANDS = (
    ScoreBand(5, Decimal("500.00")),
    ScoreBand(4, Decimal("200.00")),
    ScoreBand(3, Decimal("50.00")),
    ScoreBand(2, Decimal("0.00")),
)

# Every metric falls back to 1: never booked, no bookings, no revenue.
_LOWEST_SCORE = 1

# feature_dataset_contract.md section 3: the Sprint 1 columns RFM is derived
# from. Absence means the pipeline output is malformed, not that the customer
# is inactive, so compute_rfm refuses the row instead of defaulting it to zero.
_REQUIRED_INPUT_COLUMNS = ("days_since_last_booking", "booking_count", "total_revenue")


def calc_r_score(recency_days: int | None) -> int:
    if recency_days is None:
        # No booking in Booking Count Scope; total_booking.md treats this as
        # "chưa phát sinh", which is the bottom band rather than a missing value.
        return _LOWEST_SCORE
    for band in _RECENCY_BANDS:
        if recency_days <= band.bound:
            return band.score
    return _LOWEST_SCORE


def calc_f_score(frequency_cnt: int) -> int:
    for band in _FREQUENCY_BANDS:
        if frequency_cnt >= band.bound:
            return band.score
    return _LOWEST_SCORE


def calc_m_score(monetary_amt: Decimal | str | int) -> int:
    # compute_customer_metrics() returns total_revenue as Decimal while the
    # pipeline's JSON output carries it as a string, so accept both.
    amount = Decimal(monetary_amt)
    for band in _MONETARY_BANDS:
        if amount > band.bound:
            return band.score
    return _LOWEST_SCORE


def compute_rfm(row: dict) -> dict:
    # rfm_feature_specification.md section 3: the 8 RFM columns are extended
    # columns appended to the 11 Sprint 1 columns, which must survive untouched.
    missing = [column for column in _REQUIRED_INPUT_COLUMNS if column not in row]
    if missing:
        raise KeyError(f"feature row is missing {missing}")

    recency_days = row["days_since_last_booking"]
    frequency_cnt = row["booking_count"]
    monetary_amt = row["total_revenue"]

    r_score = calc_r_score(recency_days)
    f_score = calc_f_score(frequency_cnt)
    m_score = calc_m_score(monetary_amt)

    return {
        **row,
        "recency_days": recency_days,
        "frequency_cnt": frequency_cnt,
        "monetary_amt": monetary_amt,
        "r_score": r_score,
        "f_score": f_score,
        "m_score": m_score,
        "rfm_code": f"R{r_score}F{f_score}M{m_score}",
        "rfm_sum": r_score + f_score + m_score,
    }


def run_case(case_dir: Path) -> list[dict]:
    # Same MockTransport harness as build_and_run.py: serve the case fixture as
    # if it were Team A, so the features come from the real pipeline rather than
    # from a second implementation of the metric formulas.
    def transport(request):
        name = request.url.path.rsplit("/", 1)[-1] + ".json"
        payload = json.loads((case_dir / name).read_text(encoding="utf-8"))
        return httpx.Response(200, json=payload, request=request)

    tmp = Path(tempfile.mkdtemp(prefix="rfm-"))
    try:
        with httpx.Client(
            base_url="http://team-a/api/v1",
            transport=httpx.MockTransport(transport),
        ) as http:
            with TeamAClient("http://team-a/api/v1", client=http) as client:
                result = run_sprint1(
                    client, tmp / "raw", tmp / "out", tmp / "rep", AS_OF,
                    source_mode=SourceMode.backtest,
                )
        return json.loads(
            (tmp / "out" / result["run_id"] / "customer_feature_dataset.json")
            .read_text(encoding="utf-8")
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    print(f"Chạy RFM Calculator trên {len(CASE_DIRS)} case...\n")

    all_rows: list[dict] = []
    for case_dir in CASE_DIRS:
        features = run_case(case_dir)
        all_rows.extend(compute_rfm(row) for row in features)
        print(f"  {case_dir.name}: {len(features)} customer(s)")

    out_path = HERE / "rfm_feature_dataset_sample.json"
    out_path.write_text(
        json.dumps(all_rows, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"\nOutput: {out_path}  ({len(all_rows)} rows tổng)\n")

    print("=" * 50)
    print("DISTRIBUTION SUMMARY (paste vào rfm_distribution_summary.md)")
    print("=" * 50)

    for title, column, labels in (
        (
            "R Score (Recency)",
            "r_score",
            {5: "<= 30 ngày", 4: "31-90 ngày", 3: "91-180 ngày", 2: "181-365 ngày", 1: "> 365 ngày / null"},
        ),
        (
            "F Score (Frequency)",
            "f_score",
            {5: ">= 6 booking", 4: "4-5 booking", 3: "2-3 booking", 2: "1 booking", 1: "0 booking"},
        ),
        (
            "M Score (Monetary)",
            "m_score",
            {5: "> 500 USD", 4: "200.01-500 USD", 3: "50.01-200 USD", 2: "0.01-50 USD", 1: "= 0 USD"},
        ),
    ):
        print(f"\n### {title}")
        print(f"| {column} | Ý nghĩa | Số customer |")
        print("|:---:|---|:---:|")
        distribution = Counter(row[column] for row in all_rows)
        for score in range(5, 0, -1):
            print(f"| {score} | {labels[score]} | {distribution.get(score, 0)} |")

    print("\n### RFM Code (top 10)")
    print("| rfm_code | Số customer |")
    print("|:---:|:---:|")
    for code, count in Counter(row["rfm_code"] for row in all_rows).most_common(10):
        print(f"| `{code}` | {count} |")

    print("\n### RFM Sum distribution")
    print("| rfm_sum | Số customer |")
    print("|:---:|:---:|")
    for rfm_sum, count in sorted(Counter(row["rfm_sum"] for row in all_rows).items()):
        print(f"| {rfm_sum} | {count} |")

    print("\n" + "=" * 50)
    print(f"Tổng: {len(all_rows)} dòng customer từ {len(CASE_DIRS)} case.")
    print("Lưu ý: dữ liệu này là từ fixture kiểm thử, KHÔNG phải dữ liệu thật.")
    print("Cần chạy lại trên dữ liệu thật từ Team A trước khi Sprint 2 chốt ngưỡng.")


if __name__ == "__main__":
    main()
