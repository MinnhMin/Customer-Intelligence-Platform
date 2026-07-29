"""RFM Calculator — S1-ANL-04 Bonus Task (Gối đầu Sprint 2).

Đọc customer_feature_dataset từ Sprint 1 pipeline (qua MockTransport)
cho cả 17 case verification, áp dụng bảng quy tắc tính điểm RFM theo
docs/sprint1/minh/rfm_feature_specification.md §2, và xuất ra:

  verification/rfm_feature_dataset_sample.json  — per-customer RFM features
  stdout                                        — distribution summary

Chạy:
  $env:PYTHONPATH = "src"
  python docs/sprint1/minh/verification/rfm_calculator.py
  Remove-Item Env:PYTHONPATH

Không đụng src/ — chỉ đọc output của pipeline, mọi tính toán RFM là
Python thuần không phụ thuộc vào bất kỳ module nào trong src/.
"""

import json
import shutil
import tempfile
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.sprint1 import run_sprint1

HERE = Path(__file__).parent
AS_OF = date(2026, 7, 23)
CASE_DIRS = sorted(HERE.glob("case-??"))


# ---------------------------------------------------------------------------
# Bảng quy tắc chấm điểm — rfm_feature_specification.md §2.2
# ---------------------------------------------------------------------------

def calc_r_score(recency_days) -> int:
    """Recency Score: càng đặt gần đây thì điểm càng cao (5 tốt nhất)."""
    if recency_days is None:
        return 1  # chưa từng đặt phòng
    if recency_days <= 30:
        return 5
    if recency_days <= 90:
        return 4
    if recency_days <= 180:
        return 3
    if recency_days <= 365:
        return 2
    return 1


def calc_f_score(frequency_cnt: int) -> int:
    """Frequency Score: đặt càng nhiều thì điểm càng cao (5 tốt nhất)."""
    if frequency_cnt >= 6:
        return 5
    if frequency_cnt >= 4:
        return 4
    if frequency_cnt >= 2:
        return 3
    if frequency_cnt == 1:
        return 2
    return 1  # 0 booking


def calc_m_score(monetary_amt: str) -> int:
    """Monetary Score: chi tiêu càng nhiều thì điểm càng cao (5 tốt nhất)."""
    amt = Decimal(monetary_amt)
    if amt > Decimal("500.00"):
        return 5
    if amt > Decimal("200.00"):
        return 4
    if amt > Decimal("50.00"):
        return 3
    if amt > Decimal("0.00"):
        return 2
    return 1  # = 0, chưa phát sinh doanh thu


def compute_rfm(row: dict) -> dict:
    """Gắn 8 cột RFM mới vào một dòng feature hiện có.

    Các cột RFM mới (Extended Columns) — không ghi đè 11 cột Sprint 1:
      recency_days, frequency_cnt, monetary_amt  (Tầng 1 — Raw)
      r_score, f_score, m_score, rfm_code, rfm_sum  (Tầng 2 — Score)
    """
    recency_days = row.get("days_since_last_booking")
    frequency_cnt = row.get("booking_count", 0) or 0
    monetary_amt = row.get("total_revenue", "0") or "0"

    r = calc_r_score(recency_days)
    f = calc_f_score(frequency_cnt)
    m = calc_m_score(monetary_amt)

    return {
        # --- 11 cột Sprint 1 giữ nguyên ---
        **row,
        # --- 8 cột RFM mở rộng ---
        "recency_days": recency_days,
        "frequency_cnt": frequency_cnt,
        "monetary_amt": monetary_amt,
        "r_score": r,
        "f_score": f,
        "m_score": m,
        "rfm_code": f"R{r}F{f}M{m}",
        "rfm_sum": r + f + m,
    }


# ---------------------------------------------------------------------------
# Runner — dùng lại harness MockTransport giống build_and_run.py
# ---------------------------------------------------------------------------

def run_case(case_dir: Path) -> list[dict]:
    """Chạy pipeline Sprint 1 trên fixture của 1 case, trả về feature rows."""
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
                result = run_sprint1(client, tmp / "raw", tmp / "out", tmp / "rep", AS_OF)
        features = json.loads(
            (tmp / "out" / result["run_id"] / "customer_feature_dataset.json")
            .read_text(encoding="utf-8")
        )
        return features
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print(f"Chạy RFM Calculator trên {len(CASE_DIRS)} case...\n")

    all_rows: list[dict] = []
    for case_dir in CASE_DIRS:
        features = run_case(case_dir)
        for row in features:
            all_rows.append(compute_rfm(row))
        print(f"  {case_dir.name}: {len(features)} customer(s)")

    # --- Xuất JSON sample ---
    out_path = HERE / "rfm_feature_dataset_sample.json"
    out_path.write_text(
        json.dumps(all_rows, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"\nOutput: {out_path}  ({len(all_rows)} rows tổng)\n")

    # --- In phân bố để paste vào rfm_distribution_summary.md ---
    print("=" * 50)
    print("DISTRIBUTION SUMMARY (paste vào rfm_distribution_summary.md)")
    print("=" * 50)

    print("\n### R Score (Recency)")
    print("| r_score | Ý nghĩa | Số customer |")
    print("|:---:|---|:---:|")
    labels = {5: "<= 30 ngày", 4: "31-90 ngày", 3: "91-180 ngày", 2: "181-365 ngày", 1: "> 365 ngày / null"}
    r_dist = Counter(r["r_score"] for r in all_rows)
    for score in range(5, 0, -1):
        print(f"| {score} | {labels[score]} | {r_dist.get(score, 0)} |")

    print("\n### F Score (Frequency)")
    print("| f_score | Ý nghĩa | Số customer |")
    print("|:---:|---|:---:|")
    f_labels = {5: ">= 6 booking", 4: "4-5 booking", 3: "2-3 booking", 2: "1 booking", 1: "0 booking"}
    f_dist = Counter(r["f_score"] for r in all_rows)
    for score in range(5, 0, -1):
        print(f"| {score} | {f_labels[score]} | {f_dist.get(score, 0)} |")

    print("\n### M Score (Monetary)")
    print("| m_score | Ý nghĩa | Số customer |")
    print("|:---:|---|:---:|")
    m_labels = {5: "> 500 USD", 4: "200.01-500 USD", 3: "50.01-200 USD", 2: "0.01-50 USD", 1: "= 0 USD"}
    m_dist = Counter(r["m_score"] for r in all_rows)
    for score in range(5, 0, -1):
        print(f"| {score} | {m_labels[score]} | {m_dist.get(score, 0)} |")

    print("\n### RFM Code (top 10)")
    print("| rfm_code | Số customer |")
    print("|:---:|:---:|")
    for code, count in Counter(r["rfm_code"] for r in all_rows).most_common(10):
        print(f"| `{code}` | {count} |")

    print("\n### RFM Sum distribution")
    print("| rfm_sum | Số customer |")
    print("|:---:|:---:|")
    for s, count in sorted(Counter(r["rfm_sum"] for r in all_rows).items()):
        print(f"| {s} | {count} |")

    print("\n" + "=" * 50)
    print(f"Tổng: {len(all_rows)} dòng customer từ {len(CASE_DIRS)} case.")
    print("Lưu ý: dữ liệu này là từ fixture kiểm thử, KHÔNG phải dữ liệu thật.")
    print("Cần chạy lại trên dữ liệu thật từ Team A trước khi Sprint 2 chốt ngưỡng.")


if __name__ == "__main__":
    main()
