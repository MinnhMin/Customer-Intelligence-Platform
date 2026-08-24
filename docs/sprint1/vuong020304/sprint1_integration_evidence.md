# Bằng Chứng Tích Hợp Sprint 1

## Phạm Vi

Tài liệu này là bằng chứng review cho `S1-INT-01`. Tài liệu chứng minh
pipeline Sprint 1 chạy đầu-cuối bằng contract của Team A và các response HTTP
mock có contract. Tài liệu không khẳng định backend Team A thật đã sẵn sàng.

Contract và fixture response:

- `team-b-api-contract/openapi.yaml`
- `team-b-api-contract/mock-data/customers.json`
- `team-b-api-contract/mock-data/hotels.json`
- `team-b-api-contract/mock-data/bookings.json`
- `team-b-api-contract/mock-data/transactions.json`

Lần chạy acceptance sử dụng `as_of_date = 2026-07-23` và base URL
`http://team-a/api/v1`. `httpx.MockTransport` cung cấp response cho bốn
fixture. Backend Team A thật phải cung cấp đúng path, envelope và schema được
định nghĩa trong `openapi.yaml`.

## Luồng E2E

```text
TeamAClient GET /customers
TeamAClient GET /hotels
TeamAClient GET /bookings
TeamAClient GET /transactions
-> raw snapshots + manifest.json
-> phân giải identity / Customer Dataset
-> metrics Booking và Transaction / Customer Feature Dataset
-> Data Quality Report
```

Client thực hiện các request thực tế sau:

```text
/api/v1/customers
/api/v1/hotels
/api/v1/bookings
/api/v1/transactions
```

Manifest ghi các tên endpoint logic:

```text
/customers, /hotels, /bookings, /transactions
```

File OpenAPI là tài liệu tham chiếu contract. Bốn file JSON mock được test
transport nạp vào; các Pydantic Team A contract model kiểm tra envelope và
từng record response. Test này không có runtime OpenAPI validator.

| Request | OpenAPI operation ID |
|---|---|
| `GET /customers` | `list_customers_customers_get` |
| `GET /hotels` | `list_hotels_hotels_get` |
| `GET /bookings` | `list_bookings_bookings_get` |
| `GET /transactions` | `list_transactions_transactions_get` |

## Kiểm Thử Acceptance

Chạy acceptance test tập trung bằng lệnh:

```powershell
pytest tests/integration/test_sprint1_pipeline.py::test_sprint1_pipeline_acceptance_e2e -v
```

Test sử dụng biến thể fixture có Booking mồ côi Hotel để chứng minh event DQ
tham chiếu vẫn được giữ trong report, trong khi Booking vẫn thuộc phạm vi
tính metric.

## Artifact Được Sinh

Với một lần chạy có `<run_id>`, pipeline sinh các file:

```text
data/raw/<run_id>/customers.json
data/raw/<run_id>/hotels.json
data/raw/<run_id>/bookings.json
data/raw/<run_id>/transactions.json
data/raw/<run_id>/manifest.json
data/output/<run_id>/customer_dataset.json
data/output/<run_id>/customer_feature_dataset.json
data/reports/<run_id>/data_quality_report.json
```

Counts của acceptance:

| Artifact | Số dòng/item |
|---|---:|
| Customer input | 5 |
| Hotel input | 3 |
| Booking input | 5 |
| Transaction input | 4 |
| Customer Dataset | 5 |
| Customer Feature Dataset | 5 |

Manifest chứa bốn checksum input và hai checksum output. Acceptance test
recompute SHA-256 từ mọi file input và output được sinh, sau đó đối chiếu toàn
bộ checksum map với manifest.

## Output Đại Diện

Customer 1 trong `customer_dataset.json`:

```json
{
  "customer_id": 1,
  "name": "Nguyen Van A",
  "email": "nguyen.van.a@seed.internal",
  "phone": "0910000001",
  "gender": "male",
  "birthday": "1990-05-12",
  "nationality": "Vietnamese"
}
```

Customer 1 trong `customer_feature_dataset.json`:

```json
{
  "customer_id": 1,
  "booking_count": 1,
  "total_revenue": "170.00",
  "avg_spending": "85.00",
  "first_booking_date": "2026-07-01",
  "last_booking_date": "2026-07-01",
  "days_since_last_booking": 22,
  "favorite_hotel_id": 99999,
  "favorite_location": null
}
```

Hai dataset có cùng customer ID: `1, 2, 3, 4, 5`. Customer 5 không có
Booking trong phạm vi nhưng vẫn xuất hiện với `booking_count=0`,
`total_revenue="0"`, `avg_spending` là `null` và các field favorite hotel là
`null`.

## Truy Vết Data Quality

Report có status `COMPLETE` và output row count là `5` cho cả hai dataset. Có
ba audit event:

- Một accepted audit event `null_gender` cho customer 5 (`count=1`).
- Một Data Quality Issue `orphan_booking_hotel`.
- Một Data Quality Issue `favorite_hotel_unmapped`.

Booking mồ côi Hotel vẫn thuộc metric scope, nên
`quarantined_booking_count=0`. `favorite_hotel_id=99999` được giữ nguyên và
chỉ `favorite_location` bị chuyển thành `null`. Report ghi nhận
`booking_to_hotel.issue_count=1` và có thể truy xuất tại:

```text
data/reports/<run_id>/data_quality_report.json
```

`issue_summary` của report cung cấp count và example cho cả hai loại issue liên
quan đến Hotel.

## Tái Lập

Chạy proof reproducibility riêng bằng lệnh:

```powershell
pytest tests/integration/test_sprint1_pipeline.py::test_sprint1_pipeline_is_reproducible_for_same_input -v
```

Test so sánh cả bốn raw snapshot, snapshot/output checksum map trong manifest,
base URL và hai output dataset giữa hai lần chạy cùng input. Proof chứng minh
cùng input tạo cùng dataset và checksum. Pipeline vẫn có giới hạn đã biết:
chưa có stale-update detection giữa các lần chạy do chưa lưu persisted state.

## Kết Quả Verification

Verification thực hiện ngày `2026-07-29`:

| Lệnh | Kết quả |
|---|---|
| `pytest tests/integration/test_sprint1_pipeline.py::test_sprint1_pipeline_acceptance_e2e tests/integration/test_sprint1_pipeline.py::test_sprint1_pipeline_is_reproducible_for_same_input -v` | `2 passed` |
| `pytest tests/integration/test_sprint1_pipeline.py -v` | `8 passed` |
| `pytest -v` | `79 passed in 1.85s` |
| `git diff --check` | Không có lỗi |

Không có runtime output được sinh dưới `data/` được commit cùng evidence này.

## Giới Hạn

Đây là bằng chứng tích hợp mock có contract. Tài liệu sử dụng
`team-b-api-contract/openapi.yaml` làm contract reference và dùng Pydantic
contract tests để kiểm tra shape của fixture response; test không chạy runtime
OpenAPI validator. Test kiểm tra ingestion của client, snapshot, identity
resolution, metrics, dataset và Data Quality Report. Test không chứng minh
availability, latency hoặc behavior vận hành của backend Team A thật. Backend
Team A thật phải triển khai đúng contract trong
`team-b-api-contract/openapi.yaml`.
