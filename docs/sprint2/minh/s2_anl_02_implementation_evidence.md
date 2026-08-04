# S2-ANL-02 Customer Insight API - Implementation Evidence

Tài liệu bàn giao và bằng chứng triển khai cho task **S2-ANL-02 (Customer Insight API)**. Contract nguồn: [customer_insight_api_spec.md](customer_insight_api_spec.md).

## 1. Mục tiêu và phạm vi

S2-ANL-02 cung cấp một API read-only phục vụ tra cứu insight của từng khách hàng trên nền dữ liệu Sprint 1 và Sprint 2:

- Đọc Customer Profile / Feature Dataset (Sprint 1) và Customer Score Dataset (S2-DATA-03) trực tiếp từ đĩa.
- **Không** tính lại score hay segment; chỉ đọc kết quả đã publish.
- **Không** trả PII không cần thiết (email, phone, birthday bị loại khỏi payload profile).
- Các path Sprint 2 để dạng unversioned; việc gộp `/v1` là phạm vi Sprint 3 và không thuộc service này.

## 2. Các endpoint đã triển khai

| Endpoint | Mô tả | Mã trạng thái chính |
| --- | --- | --- |
| `GET /customer/{id}/profile` | Profile + feature (feature có thể `UNAVAILABLE_PREVALIDATION`) | 200, 400, 404, 500 |
| `GET /customer/{id}/segment` | Segment của khách đã được chấm | 200, 400, 404, 409, 500 |
| `GET /customer/{id}/score` | Điểm RFM của khách đã được chấm | 200, 400, 404, 409, 500 |
| `GET /segments` | Catalog sáu segment chính thức | 200, 500 |
| `GET /health` | Liveness probe | 200 |

Bảng mã lỗi (`api/errors.py`):

| Code | HTTP | Ý nghĩa |
| --- | --- | --- |
| `INVALID_CUSTOMER_ID` | 400 | `{id}` không phải số nguyên dương |
| `CUSTOMER_NOT_FOUND` | 404 | Không có customer, hoặc customer bị quarantine |
| `SCORE_NOT_READY` | 409 | Customer hợp lệ nhưng Score Dataset chưa có dòng/chưa cấu hình |
| `INTERNAL_ERROR` | 500 | Snapshot nguồn không đọc được |

`GET /segments` trả về sáu segment theo thứ tự precedence: Churn Risk (1), VIP (2), High Value (3), New Customer (4), Inactive (5), Potential (6 - fallback).

## 3. Nguồn dữ liệu và lineage

API phục vụ hai snapshot độc lập, chọn qua biến môi trường:

- **`SOURCE_RUN_ID`** - trỏ tới snapshot Sprint 1 (Customer Profile + Feature Dataset). Backing cho `/profile`, quyết định tồn tại/quarantine cho `/segment` và `/score`, và cấp metadata cho `/segments`. `/profile` hoạt động ngay cả khi chưa có score run.
- **`SCORE_DATASET_RUN_ID`** - trỏ tới Customer Score Dataset đã publish (S2-DATA-03) mà `/segment` và `/score` đọc dòng từ đó. Khi chưa cấu hình hoặc thiếu artifact, khách hợp lệ non-quarantine trả `409 SCORE_NOT_READY`.

**Kiểm tra lineage:** khi nạp Score Dataset, API đọc `score_dataset_result.json` và từ chối phục vụ nếu:

- `run_id` không khớp `SCORE_DATASET_RUN_ID`;
- `status` khác `COMPLETE`;
- `source_run_id` trong report khác `SOURCE_RUN_ID` đang cấu hình;
- `dataset_path` không khớp run.

Điều này ngăn việc phục vụ segment/score từ một run có nguồn khác với Profile/Feature đang cấu hình (misconfigured lineage).

## 4. Mock-backed integration demo

Khi API Team A live chưa sẵn sàng, dùng mock local backed-by-contract tại `tools/mock_team_a.py` để chạy toàn bộ pipeline và smoke test API. Mock trả nguyên văn fixture đã commit trong `team-b-api-contract/mock-data/`; không auth, không database, không business logic.

### 4.1. Cài dependency

```powershell
python -m pip install -e ".[dev]"
```

### 4.2. Terminal 1 - khởi động mock server

Bind `127.0.0.1:8000`; đổi cổng bằng `--port` hoặc biến môi trường `MOCK_TEAM_A_PORT`.

```powershell
python tools/mock_team_a.py
```

### 4.3. Terminal 2 - trỏ pipeline vào mock rồi chạy Sprint 1 → S2-DATA-03

Mỗi lệnh in ra một dict chứa `run_id`; copy giá trị đó sang lệnh kế tiếp như chú thích.

```powershell
$env:TEAM_A_BASE_URL = "http://127.0.0.1:8000/api/v1"

# Sprint 1: Customer Profile + Feature Dataset. run_id -> SOURCE_RUN_ID
customer-intelligence run-sprint1 --as-of-date 2026-07-23

# S2-DATA-01: prevalidation. run_id -> PREVALIDATION_RUN_ID
customer-intelligence run-sprint2-prevalidation --source-run-id <SOURCE_RUN_ID>

# S2-DATA-02: RFM scoring. run_id -> SCORING_RUN_ID
customer-intelligence run-sprint2-scoring --source-run-id <SOURCE_RUN_ID> --prevalidation-run-id <PREVALIDATION_RUN_ID>

# S2-C360-03: segmentation. run_id -> SEGMENTATION_RUN_ID
customer-intelligence run-sprint2-segmentation --source-run-id <SOURCE_RUN_ID> --prevalidation-run-id <PREVALIDATION_RUN_ID>

# S2-DATA-03: customer_score_dataset.json. run_id -> SCORE_DATASET_RUN_ID
customer-intelligence run-sprint2-score-dataset --source-run-id <SOURCE_RUN_ID> --prevalidation-run-id <PREVALIDATION_RUN_ID> --scoring-run-id <SCORING_RUN_ID> --segmentation-run-id <SEGMENTATION_RUN_ID>
```

Artifact sinh ra:

```text
data/output/<SOURCE_RUN_ID>/customer_dataset.json
data/output/<SOURCE_RUN_ID>/customer_feature_dataset.json
data/reports/sprint2/<PREVALIDATION_RUN_ID>/prevalidation_result.json
data/reports/sprint2/<SCORING_RUN_ID>/scoring_result.json
data/reports/sprint2/<SEGMENTATION_RUN_ID>/segmentation_result.json
data/output/sprint2/<SCORE_DATASET_RUN_ID>/customer_score_dataset.json
data/reports/sprint2/<SCORE_DATASET_RUN_ID>/score_dataset_result.json
```

### 4.4. Cấu hình run ID cho Insight API

Mở file `.env` và điền hai run ID đã in ở bước 4.3 (đây là nội dung ghi vào `.env`, không phải lệnh PowerShell):

```dotenv
SOURCE_RUN_ID=<run_id của run-sprint1>
SCORE_DATASET_RUN_ID=<run_id của run-sprint2-score-dataset>
```

### 4.5. Chạy Insight API

Mock Team A vẫn đang chiếm port `8000`, nên chạy Insight API ở port `8001` để tránh xung đột:

```powershell
uvicorn customer_intelligence.api.app:app --host 127.0.0.1 --port 8001
```

Nếu không còn cần mock (pipeline đã chạy xong), có thể dừng mock trước rồi chạy API ở port `8000`.

### 4.6. Smoke test 200 / 404

Các request đại diện và mã trạng thái kỳ vọng (customer id phụ thuộc dữ liệu run):

```powershell
# 200 - segment catalog và khách đã được chấm
curl http://127.0.0.1:8001/segments
curl http://127.0.0.1:8001/customer/1/profile
curl http://127.0.0.1:8001/customer/1/segment
curl http://127.0.0.1:8001/customer/1/score

# 404 - customer không tồn tại hoặc bị quarantine
curl http://127.0.0.1:8001/customer/999999/segment
```

### 4.7. Smoke test 409 (SCORE_NOT_READY)

Với artifact mock hiện tại, mọi khách hợp lệ đều đã có score row nên `/segment` và `/score` không tự sinh 409. Để tái hiện được 409:

1. Tạm để trống hoặc bỏ `SCORE_DATASET_RUN_ID` trong `.env`.
2. Restart Insight API ở port `8001`:

   ```powershell
   uvicorn customer_intelligence.api.app:app --host 127.0.0.1 --port 8001
   ```

3. Gọi các endpoint đọc Score Dataset, kỳ vọng `409 SCORE_NOT_READY`:

   ```powershell
   curl http://127.0.0.1:8001/customer/1/segment
   curl http://127.0.0.1:8001/customer/1/score
   ```

4. Khôi phục `SCORE_DATASET_RUN_ID` trong `.env` và restart API để hai endpoint trả lại 200.

## 5. Evidence chạy hiện có

Kết quả chạy mock-backed demo ngày 2026-08-04:

- **SOURCE_RUN_ID:** `20260804T105746Z-67f2362c`
- **SCORE_DATASET_RUN_ID:** `20260804T105748Z-94860992`
- Customer Score Dataset report `status = COMPLETE`, `valid_count = 5`.
- **223** automated test passed (`python -m pytest -q`).
- Mock server và Insight API đã smoke test qua HTTP thật: `/health` OK; bốn endpoint Team A trả 200; bốn endpoint Insight API (`/segments`, `/customer/1/profile|segment|score`) trả 200 với run ID sinh từ mock.

## 6. Giới hạn

- Đây là **mock-backed integration demo**, không phải bằng chứng tích hợp với Team A live deployment.
- Chưa chứng minh availability, latency hay behavior của Team A API thật.
- Mock server (`tools/mock_team_a.py`) chỉ phục vụ phát triển/demo; **không** được coi là hạ tầng production của Team A.
- Phân bố dữ liệu mock nhỏ (5 khách hợp lệ), chưa đủ để đánh giá threshold segmentation hay phân phối score ở quy mô thật.
