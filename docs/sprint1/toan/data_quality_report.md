# S1-DATA-05: Data Quality Report

| Field | Value |
|---|---|
| **Task** | `S1-DATA-05` — Phát hành Data Quality Report |
| **Owner** | Nguyễn Khánh Toàn |
| **Reviewer** | Cao Đặng Quốc Vương (tuân thủ Identity Business Rules); Nguyễn Tuấn Minh (đúng công thức metric) |
| **Trạng thái** | **DONE** |
| **Phụ thuộc** | `S1-DATA-02`, `S1-DATA-03`, `S1-DATA-04` |

## 1. Cách sinh report

Report được `run_sprint1()` (`src/customer_intelligence/pipelines/sprint1.py`) tự động sinh mỗi lần chạy pipeline, ghi tại `data/reports/<run_id>/data_quality_report.json`. Thư mục `data/reports/` nằm trong `.gitignore` vì là output runtime, đổi theo dữ liệu Team A tại thời điểm chạy — tài liệu này là bản mô tả schema **được commit**, kèm 2 bản mẫu thật để review mà không cần tự chạy code.

Chạy lại:

```powershell
customer-intelligence run-sprint1 --as-of-date <YYYY-MM-DD>
```

hoặc bằng chứng tự động: `tests/integration/test_sprint1_pipeline.py::test_data_quality_report_is_complete_and_self_contained`.

## 2. Schema

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `run_id` | string | Định danh lần chạy, khớp `manifest.json` cùng thư mục `data/raw/<run_id>/`. |
| `status` | string | `"COMPLETE"` khi pipeline chạy hết không lỗi hạ tầng. |
| `total_input_counts` | object | Tổng số record **thô** nhận từ Team A theo từng entity (`customers`/`hotels`/`bookings`/`transactions`), gồm cả record lỗi cấu trúc. |
| `output_row_counts` | object | Số dòng thực tế trong `customer_dataset.json` và `customer_feature_dataset.json`. |
| `quarantined_customer_count` | integer | Customer bị loại (cấu trúc lỗi hoặc bị `S1-DATA-02` quarantine). |
| `quarantined_booking_count` | integer | Booking bị loại (cấu trúc lỗi hoặc bị `S1-DATA-03` quarantine). |
| `quarantined_transaction_count` | integer | Số raw Transaction rows thực tế bị loại do Data Quality Issue; không phải số audit event (không tính loại êm ngoài phạm vi nghiệp vụ — xem mục 4). |
| `affected_customer_count` | integer | Số customer **riêng biệt** bị ảnh hưởng bởi booking mồ côi (không phải số booking). |
| `audit_event_count` | integer | Tổng audit event tích lũy từ `S1-DATA-02`/`S1-DATA-03`/`S1-DATA-04`. |
| `issue_summary` | object | Count + tối đa 3 ví dụ chi tiết theo từng `event_type` — xem mục 3 để map sang Data Quality Checklist. |
| `referential_consistency` | object | Kết quả kiểm tra từng quan hệ Customer↔Booking↔Hotel↔Transaction, gồm `checked`, `consistent` và `issue_count`. |
| `cancelled_booking_handling` | object | Số booking `cancelled` + xác nhận cách xử lý khớp Business Definition đã duyệt. |
| `reproducibility_evidence` | object | Trỏ tới checksum trong `manifest.json` cùng `run_id` và test tự động chứng minh tái lập. |
| `known_limitations` | array | Giới hạn đã biết — hiện tại chỉ còn: cross-run `stale_update` detection hoãn lại vì pipeline chưa persist state giữa các lần chạy (`docs/sprint1/vuong020304/identity_business_rules.md` mục 5). |

## 3. Ánh xạ `event_type` → Data Quality Checklist (Sprint 1 DoD)

| # | Mục checklist | `event_type` | Sinh ra ở |
|---|---|---|---|
| 1 | Email hợp lệ, đếm + ví dụ + cách xử lý | `invalid_email` | `S1-DATA-02` |
| 2 | Phone chuẩn hóa nhất quán, thay đổi + không xử lý được | `phone_normalized`, `invalid_phone` | `S1-DATA-02` |
| 3 | Customer trùng — hợp nhất + cách ly | `exact_duplicate`, `normalization_equivalent`, `same_timestamp_conflict`, `historical_record`, `field_change` | `S1-DATA-02` |
| 4 | Null theo field, phân biệt bắt buộc-thiếu vs tùy chọn-chấp-nhận | `null_gender`, `null_birthday`, `null_nationality` (`audit`, chấp nhận) vs `missing_customer_id`, `invalid_structure` (`data_quality_issue`, lỗi) | `S1-DATA-02` |
| 5 | Booking mồ côi — booking và customer bị ảnh hưởng | `orphan_booking_customer`, `orphan_booking_hotel` (+ field `affected_customer_count` ở gốc report) | `S1-DATA-03` |
| — | Ngày sai định dạng / cấu trúc booking lỗi | `invalid_date_format`, `invalid_structure` | `S1-DATA-03` |
| — | Booking trùng ID — deduplicate hoặc quarantine nhóm xung đột | `duplicate_booking_same_contribution`, `duplicate_booking_conflicting` | `S1-DATA-03` |
| 6 | Tính nhất quán tham chiếu Customer-Booking-Hotel được xác nhận | field `referential_consistency` ở gốc report | `S1-DATA-03`/`S1-DATA-04` |
| 7 | Cách xử lý booking hủy được kiểm tra theo metric đã duyệt | field `cancelled_booking_handling` ở gốc report | `S1-DATA-04` |
| — | Transaction lỗi (revenue) | `invalid_amount`, `invalid_timezone`, `non_usd_currency`, `orphan_transaction_booking`, `cancelled_parent_booking`, `duplicate_transaction_same_contribution`, `duplicate_transaction_conflicting` | `S1-DATA-04` |
| — | Favorite location không xác định được | `favorite_hotel_unmapped`, `favorite_hotel_city_missing` | `S1-DATA-04` |
| 8 | Số dòng sinh/loại + bằng chứng tái lập | `output_row_counts`, `quarantined_*_count`, field `reproducibility_evidence` | Toàn pipeline |
| 9 | Mọi nhóm vấn đề truy vết được tới report | `issue_summary` gộp cả 4 nguồn (`S1-DATA-02/03/04` + feature dataset) | Toàn pipeline |

## 4. Loại êm không tính Data Quality Issue

Một số trường hợp bị loại khỏi dataset nhưng **không** phải lỗi dữ liệu — không xuất hiện trong `issue_summary`, không cộng vào `quarantined_transaction_count`:

| Trường hợp | Lý do |
|---|---|
| Booking `pending`/`cancelled` | Ngoài Booking Count Scope theo thiết kế (`docs/sprint1/minh/valid_booking_scope.md`) |
| Transaction `pending`/`failed`/`refunded` | Ngoài Paid Transaction Scope theo thiết kế |
| Transaction `created_at` từ `00:00:00 UTC+07:00` ngày kế tiếp `as_of_date` | Ngoài snapshot hiện tại theo ngày Việt Nam, không phải lỗi (`docs/sprint1/minh/total_revenue.md`) |

## 5. Bản mẫu 1 — dữ liệu sạch (`team-b-api-contract/mock-data/`, `as_of_date=2026-07-23`)

```json
{
  "run_id": "20260728T084800Z-26269248",
  "status": "COMPLETE",
  "total_input_counts": { "customers": 5, "hotels": 3, "bookings": 4, "transactions": 3 },
  "output_row_counts": { "customer_dataset": 5, "customer_feature_dataset": 5 },
  "quarantined_customer_count": 0,
  "quarantined_booking_count": 0,
  "quarantined_transaction_count": 0,
  "affected_customer_count": 0,
  "audit_event_count": 1,
  "issue_summary": {
    "null_gender": {
      "count": 1,
      "examples": [{
        "customer_id": 5, "event_type": "null_gender", "event_category": "audit",
        "field": "gender", "action": "accept_null", "reason": "Optional field gender is null."
      }]
    }
  },
  "referential_consistency": {
    "customer_to_booking": { "checked": true, "consistent": true, "issue_count": 0 },
    "booking_to_hotel": { "checked": true, "consistent": true, "issue_count": 0 },
    "transaction_to_booking": { "checked": true, "consistent": true, "issue_count": 0 }
  },
  "cancelled_booking_handling": {
    "cancelled_booking_count": 1,
    "confirmation": "Cancelled bookings excluded from Booking Count Scope and Completed Booking Scope; their Transactions excluded from Paid Transaction Scope as cancelled_parent_booking."
  },
  "reproducibility_evidence": {
    "snapshot_and_output_checksums": "manifest.json (cùng run_id), field snapshot_checksums",
    "automated_proof": "tests/integration/test_sprint1_pipeline.py::test_sprint1_pipeline_is_reproducible_for_same_input"
  },
  "known_limitations": ["Cross-run stale_update detection is deferred (no persisted prior-run state yet)."]
}
```

`customer_id=5` (Yuki Tanaka) là ví dụ null tùy chọn thật trong mock-data — đúng minh họa mục 4 checklist: `event_category="audit"`, không phải lỗi.

## 6. Bản mẫu 2 — dữ liệu có lỗi tiêm chủ đích (minh họa đủ nhóm vấn đề)

Tiêm thêm vào mock-data: 1 customer email sai, 1 booking trỏ hotel không tồn tại, 1 booking trỏ customer không tồn tại, 1 transaction âm tiền, 1 transaction VND, 1 transaction trỏ booking không tồn tại.

```json
{
  "run_id": "20260728T084823Z-a41f9527",
  "status": "COMPLETE",
  "total_input_counts": { "customers": 6, "hotels": 3, "bookings": 6, "transactions": 6 },
  "output_row_counts": { "customer_dataset": 6, "customer_feature_dataset": 6 },
  "quarantined_customer_count": 0,
  "quarantined_booking_count": 1,
  "quarantined_transaction_count": 3,
  "affected_customer_count": 2,
  "audit_event_count": 8,
  "issue_summary": {
    "null_gender": { "count": 1, "examples": [{ "customer_id": 5, "field": "gender" }] },
    "invalid_email": {
      "count": 1,
      "examples": [{
        "customer_id": 6, "event_type": "invalid_email", "event_category": "data_quality_issue",
        "field": "email", "raw_value": "not an email", "action": "field_quarantine",
        "reason": "Latest email failed validation; no prior valid value available."
      }]
    },
    "orphan_booking_hotel": {
      "count": 1,
      "examples": [{
        "source_record_id": 901, "customer_id": 1, "field": "hotel_id", "raw_value": 9999,
        "action": "retain_for_metrics_null_location", "reason": "Booking references a hotel_id with no matching Hotel record."
      }]
    },
    "orphan_booking_customer": {
      "count": 1,
      "examples": [{
        "source_record_id": 902, "customer_id": 9999, "field": "customer_id", "raw_value": 9999,
        "action": "record_quarantine", "reason": "Booking references a customer_id with no accepted Customer profile."
      }]
    },
    "invalid_amount": {
      "count": 1,
      "examples": [{
        "source_record_id": 901, "field": "amount", "raw_value": "-10.00",
        "action": "record_quarantine", "reason": "Transaction amount is negative."
      }]
    },
    "non_usd_currency": {
      "count": 1,
      "examples": [{
        "source_record_id": 902, "field": "currency", "raw_value": "VND",
        "action": "record_quarantine", "reason": "Sprint 1 only accepts USD, no currency conversion."
      }]
    },
    "orphan_transaction_booking": {
      "count": 1,
      "examples": [{
        "source_record_id": 903, "field": "booking_id", "raw_value": 9999,
        "action": "record_quarantine", "reason": "Transaction references a booking_id with no matching Booking record."
      }]
    },
    "favorite_hotel_unmapped": {
      "count": 1,
      "examples": [{
        "customer_id": 1, "field": "favorite_hotel_id", "raw_value": 9999,
        "action": "null_favorite_location", "reason": "favorite_hotel_id has no matching Hotel record."
      }]
    }
  },
  "referential_consistency": {
    "customer_to_booking": { "checked": true, "consistent": false, "issue_count": 1 },
    "booking_to_hotel": { "checked": true, "consistent": false, "issue_count": 1 },
    "transaction_to_booking": { "checked": true, "consistent": false, "issue_count": 1 }
  },
  "cancelled_booking_handling": {
    "cancelled_booking_count": 1,
    "confirmation": "Cancelled bookings excluded from Booking Count Scope and Completed Booking Scope; their Transactions excluded from Paid Transaction Scope as cancelled_parent_booking."
  },
  "reproducibility_evidence": {
    "snapshot_and_output_checksums": "manifest.json (cùng run_id), field snapshot_checksums",
    "automated_proof": "tests/integration/test_sprint1_pipeline.py::test_sprint1_pipeline_is_reproducible_for_same_input"
  },
  "known_limitations": ["Cross-run stale_update detection is deferred (no persisted prior-run state yet)."]
}
```

`affected_customer_count=2` (customer `1` bị ảnh hưởng bởi booking hotel mồ côi, customer `9999` từ booking customer mồ côi) trong khi `quarantined_booking_count=1`: booking trỏ customer không tồn tại bị quarantine; booking trỏ hotel không tồn tại được giữ cho metrics và chỉ null `favorite_location`.

## 7. Tiêu chí nghiệm thu

- [x] Đối với từng nhóm vấn đề, report có tổng đầu vào (`total_input_counts`), số dòng bị ảnh hưởng, ví dụ cụ thể (`issue_summary`), cách xử lý (`action`/`reason` trong từng event) và giới hạn đã biết (`known_limitations`).
- [x] Xác nhận tính nhất quán tham chiếu (`referential_consistency`).
- [x] Xác nhận bằng chứng sinh dataset (`reproducibility_evidence`, `output_row_counts`).
- [x] Mỗi vấn đề ghi rõ đã sửa/hợp nhất/loại bỏ/cách ly/chấp nhận kèm lý do (`action` + `reason` trong mỗi audit event).
- [x] Có bản mẫu thật, không chỉ mô tả lý thuyết.
