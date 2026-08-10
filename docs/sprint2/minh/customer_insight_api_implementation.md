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
| `GET /customer/{id}/segment` | Segment + điểm tổng `customer_score` của khách đã được chấm | 200, 400, 404, 409, 500 |
| `GET /customer/{id}/score` | Điểm RFM đầy đủ (breakdown R/F/M + `customer_score`) của khách đã được chấm | 200, 400, 404, 409, 500 |
| `GET /segments` | Catalog sáu segment chính thức | 200, 500 |
| `GET /health` | Liveness probe | 200 |

Bảng mã lỗi (`api/errors.py`):

| Code | HTTP | Ý nghĩa |
| --- | --- | --- |
| `INVALID_CUSTOMER_ID` | 400 | `{id}` không phải số nguyên dương |
| `CUSTOMER_NOT_FOUND` | 404 | Không có customer; với `/segment` và `/score`, cũng áp dụng cho customer bị quarantine |
| `SCORE_NOT_READY` | 409 | Customer hợp lệ nhưng Score Dataset chưa có dòng/chưa cấu hình |
| `INTERNAL_ERROR` | 500 | Snapshot nguồn không đọc được, hoặc Score Dataset tồn tại nhưng corrupt |

`GET /customer/{id}/segment` trả về segment cùng **điểm tổng `customer_score`** (integer 0..100) lấy nguyên từ cùng dòng Customer Score Dataset mà `/score` đọc, để consumer tra cứu nhanh "segment + điểm tổng" trong một lần gọi. Breakdown Recency/Frequency/Monetary, `engagement_score` (hiện `null`, RFM-only theo `sprint2-score-rfm-v1`), `score_basis` và `formula_version` chỉ có ở `/customer/{id}/score`. Thay đổi chỉ bổ sung field response; route, envelope và error code không đổi. Vì vậy thay đổi tương thích ngược với consumer bỏ qua field chưa biết. Consumer dùng schema strict/đóng (ví dụ `additionalProperties: false`) cần cập nhật schema để chấp nhận `customer_score`.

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

## 4. Cấu hình và chạy API

API là service artifact-backed: nó đọc Profile / Feature / Score artifact đã publish trực tiếp từ đĩa và không cần Team A server để chạy hay test.

### 4.1. Cài dependency

```powershell
python -m pip install -e ".[dev]"
```

### 4.2. Cấu hình run ID cho Insight API

Mở file `.env` và điền hai run ID trỏ tới các artifact đã publish (đây là nội dung ghi vào `.env`, không phải lệnh PowerShell):

```dotenv
SOURCE_RUN_ID=<run_id của Sprint 1 Profile + Feature Dataset>
SCORE_DATASET_RUN_ID=<run_id của Customer Score Dataset (S2-DATA-03)>
```

API đọc các artifact tương ứng từ đĩa:

```text
data/output/<SOURCE_RUN_ID>/customer_dataset.json
data/output/<SOURCE_RUN_ID>/customer_feature_dataset.json
data/output/sprint2/<SCORE_DATASET_RUN_ID>/customer_score_dataset.json
data/reports/sprint2/<SCORE_DATASET_RUN_ID>/score_dataset_result.json
```

### 4.3. Chạy Insight API

```powershell
uvicorn customer_intelligence.api.app:app --host 127.0.0.1 --port 8000
```

### 4.4. Smoke test 200 / 404

Các request đại diện và mã trạng thái kỳ vọng (customer id phụ thuộc dữ liệu run):

```powershell
# 200 - segment catalog và khách đã được chấm
curl http://127.0.0.1:8000/segments
curl http://127.0.0.1:8000/customer/1/profile
curl http://127.0.0.1:8000/customer/1/segment
curl http://127.0.0.1:8000/customer/1/score

# 404 - customer không tồn tại hoặc bị quarantine
curl http://127.0.0.1:8000/customer/999999/segment
```

### 4.5. Smoke test 409 (SCORE_NOT_READY)

Với artifact mà mọi khách hợp lệ đều đã có score row, `/segment` và `/score` không tự sinh 409. Để tái hiện được 409:

1. Tạm để trống hoặc bỏ `SCORE_DATASET_RUN_ID` trong `.env`.
2. Restart Insight API:

   ```powershell
   uvicorn customer_intelligence.api.app:app --host 127.0.0.1 --port 8000
   ```

3. Gọi các endpoint đọc Score Dataset, kỳ vọng `409 SCORE_NOT_READY`:

   ```powershell
   curl http://127.0.0.1:8000/customer/1/segment
   curl http://127.0.0.1:8000/customer/1/score
   ```

4. Khôi phục `SCORE_DATASET_RUN_ID` trong `.env` và restart API để hai endpoint trả lại 200.

## 5. Automated tests

- Automated tests dùng fixture / synthetic artifact và **không** cần Team A server: `python -m pytest -q`.
- Kết quả chạy: **212** test passed.
- Bộ test phủ repository đọc artifact, các endpoint và bảng mã lỗi (200 / 400 / 404 / 409 / 500) của Insight API.

## 6. Tạo artifact mới thủ công

API chỉ đọc artifact có sẵn trên đĩa; nó không tự sinh artifact. Khi cần tạo lại Sprint 1 Profile / Feature Dataset (và từ đó chạy tiếp pipeline Sprint 2 tới Customer Score Dataset), pipeline phải gọi được Team A **live** API tại `TEAM_A_BASE_URL`. Đây là bước ngoài phạm vi S2-ANL-02.

## 7. Giới hạn

- Insight API được xác thực bằng artifact-backed tests; đây **không** phải bằng chứng tích hợp với Team A live deployment.
- Team A live integration vẫn là một dependency ngoài phạm vi S2-ANL-02; API không đảm bảo availability, latency hay behavior của Team A API thật.
- Phân bố dữ liệu artifact demo nhỏ, chưa đủ để đánh giá threshold segmentation hay phân phối score ở quy mô thật.
