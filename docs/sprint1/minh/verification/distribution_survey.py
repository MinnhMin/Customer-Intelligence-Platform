"""Bước 6 của S1-ANL-03 — khảo sát phân bố dữ liệu mock.

PowerShell:
    $env:PYTHONPATH = "src"
    python docs/sprint1/minh/verification/distribution_survey.py
    Remove-Item Env:PYTHONPATH

Hai mục tiêu:
  1. Phân bố Hotel.city — căn cứ siết quy tắc chuẩn hóa #12 ở Sprint 2.
  2. Phân bố booking_count / total_revenue — căn cứ đặt ngưỡng segmentation Sprint 2.
"""

import json
import shutil
import sys
import tempfile
import unicodedata
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import httpx

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.admission import SourceMode
from customer_intelligence.pipelines.sprint1 import run_sprint1

ROOT = Path(__file__).parents[4]
MOCK = ROOT / "team-b-api-contract" / "mock-data"
AS_OF = date(2026, 7, 23)


def fold(city: str) -> str:
    """Khóa gộp giả định: bỏ dấu, hạ chữ thường, trim. Chỉ dùng để DÒ biến thể."""
    stripped = unicodedata.normalize("NFD", city.strip().lower())
    return "".join(c for c in stripped if unicodedata.category(c) != "Mn")


def transport(request):
    name = request.url.path.rsplit("/", 1)[-1] + ".json"
    return httpx.Response(200, json=json.loads((MOCK / name).read_text(encoding="utf-8")), request=request)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    hotels = json.loads((MOCK / "hotels.json").read_text(encoding="utf-8"))["data"]

    print("=== 1. Phân bố Hotel.city ===")
    raw = Counter(h["city"] for h in hotels)
    for city, n in raw.most_common():
        flag = ""
        if city != city.strip():
            flag = "  <-- CO KHOANG TRANG THUA"
        elif not city.strip():
            flag = "  <-- RONG"
        print(f"  {n:3d}  {city!r}{flag}")
    print(f"  Tong: {len(hotels)} hotel, {len(raw)} gia tri city phan biet")

    print("\n=== 2. Do bien the (bo dau + ha chu thuong + trim) ===")
    groups = {}
    for city in raw:
        groups.setdefault(fold(city), []).append(city)
    variants = {k: v for k, v in groups.items() if len(v) > 1}
    if variants:
        for key, members in variants.items():
            print(f"  {key!r} <- {members}   (Sprint 1 GIU RIENG theo #12)")
    else:
        print("  Khong phat hien bien the nao. Quy tac trim-only cua #12 chua gay gop nham.")

    tmp = Path(tempfile.mkdtemp(prefix="survey-"))
    try:
        with httpx.Client(base_url="http://team-a/api/v1", transport=httpx.MockTransport(transport)) as http:
            with TeamAClient("http://team-a/api/v1", client=http) as client:
                result = run_sprint1(
                    client, tmp / "raw", tmp / "out", tmp / "rep", AS_OF,
                    source_mode=SourceMode.backtest,
                )
        rows = json.loads((tmp / "out" / result["run_id"] / "customer_feature_dataset.json").read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\n=== 3. Phan bo feature tren {len(rows)} customer ===")

    counts = Counter(r["booking_count"] for r in rows)
    print("  booking_count:")
    for value in sorted(counts):
        print(f"    {value} booking : {counts[value]} customer")

    revenues = sorted(Decimal(r["total_revenue"]) for r in rows)
    non_zero = [v for v in revenues if v > 0]
    print("  total_revenue:")
    print(f"    min = {revenues[0]}   max = {revenues[-1]}")
    print(f"    co doanh thu > 0 : {len(non_zero)}/{len(rows)} customer")
    if non_zero:
        mid = len(non_zero) // 2
        median = non_zero[mid] if len(non_zero) % 2 else (non_zero[mid - 1] + non_zero[mid]) / 2
        print(f"    trung vi (chi tinh > 0) = {median}")

    locations = Counter(r["favorite_location"] for r in rows)
    print("  favorite_location:")
    for loc, n in locations.most_common():
        print(f"    {loc!r}: {n}")

    avg = [r["avg_spending"] for r in rows if r["avg_spending"] is not None]
    print(f"  avg_spending: {len(avg)}/{len(rows)} customer co gia tri; null = chua co giao dich hop le")
    for value in avg:
        digits = len(value.split(".")[-1]) if "." in value else 0
        mark = "  <-- QUA 2 CHU SO THAP PHAN (D1)" if digits > 2 else ""
        print(f"    {value}{mark}")


if __name__ == "__main__":
    main()
