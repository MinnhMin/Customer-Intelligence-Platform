# Customer Intelligence - Sprint 1 Handoff

Sprint 1 tạo Customer Profile và Customer Feature Dataset có thể tái lập từ API Team A, kèm raw snapshot, manifest checksum và Data Quality Report. README này là điểm bắt đầu để Sprint 2 xác định đầu vào, chạy lại pipeline và diễn giải dữ liệu mà không cần truy cập database nguồn.

## Cài Đặt

Yêu cầu Python 3.11 trở lên.

```powershell
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Cập nhật `TEAM_A_BASE_URL` trong `.env` nếu Team A không chạy tại `http://localhost:8000/api/v1`. Các thư mục mặc định cũng có thể đổi bằng `RAW_SNAPSHOT_DIR`, `OUTPUT_DIR` và `REPORT_DIR`.

## Đầu Vào

Pipeline chỉ đọc dữ liệu qua bốn endpoint trong [OpenAPI contract của Team A](team-b-api-contract/openapi.yaml):

```text
GET /customers
GET /hotels
GET /bookings
GET /transactions
```

Pipeline không đọc trực tiếp database Team A. PostgreSQL trong `docker-compose.yml` và `src/customer_intelligence/storage/` mới là boundary chuẩn bị cho các Sprint sau; Sprint 1 chưa ghi database.

Contract, field nguồn và quan hệ Customer - Booking - Hotel - Transaction được mô tả tại [Team A Contract và Data Dictionary](docs/sprint1/vuong020304/team_a_contract_data_dictionary.md).

## Mock Team A và Insight API (S2-ANL-02)

Khi API Team A live chưa sẵn sàng, `tools/mock_team_a.py` là mock local backed-by-contract để chạy toàn bộ pipeline Sprint 1 → S2-DATA-03 và smoke test Customer Insight API (S2-ANL-02). Đây **không** phải hạ tầng production của Team A.

Hướng dẫn chi tiết mock-backed integration demo (khởi động mock, chuỗi lệnh Sprint 1 → S2-DATA-03, cấu hình `SOURCE_RUN_ID` / `SCORE_DATASET_RUN_ID`, chạy Insight API và smoke test) nằm tại [S2-ANL-02 Implementation Evidence](docs/sprint2/minh/s2_anl_02_implementation_evidence.md).

## Chạy Pipeline

```powershell
customer-intelligence run-sprint1 --as-of-date 2026-07-23
```

`as_of_date` là ngày chốt snapshot. Booking dùng `booking_date <= as_of_date`; Transaction dùng cutoff `00:00:00 UTC+07:00` của ngày kế tiếp.

Mỗi lần chạy tạo một `run_id` và ghi:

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

`manifest.json` lưu endpoint, thời điểm lấy dữ liệu, số dòng và SHA-256 checksum của bốn snapshot cùng hai dataset đầu ra. Không sửa trực tiếp các artifact của một run; cần thay đổi dữ liệu thì sửa nguồn hoặc fixture rồi chạy lại pipeline.

## Dataset Bàn Giao

### Customer Dataset

- Grain: một dòng canonical profile cho mỗi `customer_id` được chấp nhận.
- Field chính: `customer_id`, `name`, `email`, `phone`, `gender`, `birthday`, `nationality`, `created_at`, `updated_at`.
- Identity chính là `customer_id`; email và phone đã chuẩn hóa chỉ hỗ trợ phát hiện collision.

Xem [Customer 360 Model](docs/sprint1/vuong020304/customer_360_model.md) và [Customer Dictionary](docs/customer_dictionary.md).

### Customer Feature Dataset

- Grain và logical key: một dòng cho mỗi `(customer_id, as_of_date)`.
- Field chính: `booking_count`, `total_revenue`, `avg_spending`, `first_booking_date`, `last_booking_date`, `days_since_last_booking`, `favorite_hotel_id`, `favorite_location`, `as_of_date`, `data_version`.
- `total_revenue` và `avg_spending` là decimal string trong JSON; `avg_spending` làm tròn hai chữ số bằng `ROUND_HALF_UP`.
- Sprint 1 dùng `data_version = "sprint1"`.

Xem [Feature Dataset Contract](docs/sprint1/minh/feature_dataset_contract.md) và [Metric Definitions](docs/metric_definitions.md).

## Business Rules Quan Trọng

- Booking Count Scope chỉ gồm Booking `confirmed` hoặc `completed` có `booking_date <= as_of_date`.
- Favorite Hotel chỉ dùng Booking `completed`; hòa chọn `MIN(hotel_id)`.
- Paid Transaction Scope chỉ gồm Transaction `paid`, USD, trước cutoff, có Booking cha tồn tại, không `cancelled` và không bị cách ly.
- Booking Count Scope và Paid Transaction Scope độc lập. Booking tương lai đã thanh toán có thể tạo `booking_count = 0` nhưng `total_revenue > 0`; không được diễn giải `booking_count = 0` thành Customer chưa từng đặt phòng.
- Duplicate cùng đóng góp metric được deduplicate và ghi DQ event; duplicate xung đột bị cách ly toàn bộ ID.
- Booking trỏ Hotel không tồn tại vẫn được giữ cho metric; `favorite_location` trả `null` và Data Quality Report ghi nguyên nhân.

Single source of truth là [Business Definition](docs/sprint1/minh/business_definition.md). Bằng chứng 17 case nằm tại [Metric Verification Log](docs/sprint1/minh/metric_verification_log.md).

## Data Quality

`data_quality_report.json` có trạng thái `COMPLETE` và chứa:

- Tổng input và số dòng của hai dataset đầu ra.
- Số dòng Customer, Booking và Transaction bị cách ly.
- `issue_summary` gồm count và ví dụ theo từng event type.
- Kiểm tra tham chiếu Customer - Booking - Hotel và Transaction - Booking.
- Xác nhận xử lý Booking `cancelled`, checksum và bằng chứng tái lập.

Đọc [Data Quality Report Definition](docs/sprint1/toan/data_quality_report.md) trước khi dùng dataset. Sprint 2 chỉ nên dùng hai dataset đầu ra và phải giữ liên kết đến `run_id`, `as_of_date`, `data_version` cùng report tương ứng.

## Kiểm Thử Và Tái Lập

```powershell
pytest tests/integration/test_sprint1_pipeline.py -v
pytest -v
git diff --check
```

Test đầu-cuối dùng contract-backed mock HTTP để chứng minh luồng bốn API đến snapshot, manifest, Customer Dataset, Feature Dataset và Data Quality Report. Nó không chứng minh availability hoặc latency của Team A live deployment.

Xem [Sprint 1 Integration Evidence](docs/sprint1/vuong020304/sprint1_integration_evidence.md) để biết request path, count, checksum và kết quả kiểm tra đại diện.

## Giới Hạn Và Chuyển Tiếp Sprint 2

- Chưa có persisted prior-run state để phát hiện `stale_update` giữa các run.
- Chưa ghi PostgreSQL; Sprint 2 hiện dùng JSON dataset theo `run_id`.
- Contract-backed mock không thay thế smoke test với Team A live deployment.
- Phân bố mock hiện quá nhỏ để đặt segmentation threshold hoặc Customer Score đáng tin cậy.
- `Hotel.city` Sprint 1 chỉ trim; cần khảo sát dữ liệu thật trước khi gộp biến thể địa danh.
- Có thể cân nhắc `future_booking_count` ở Sprint 2; không mở rộng contract Sprint 1.
- Event `orphan_transaction_booking` hiện bao gồm cả Transaction mất parent do Booking bị cách ly; có thể tách `parent_booking_quarantined` ở Sprint 2.

Sprint 2 nên bắt đầu từ [Sprint 2 Backlog](BACKLOG/SPRINT_2_SEGMENTATION_INSIGHT.md), sử dụng contract và Business Rules đã liên kết ở trên làm đầu vào chính thức.
