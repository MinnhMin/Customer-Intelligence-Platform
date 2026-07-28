# S1-C360-04: Customer Model và Feature Dataset Review

| Field | Value |
|---|---|
| **Task** | `S1-C360-04` — Review contract Customer Model và Feature Dataset |
| **Owner** | Cao Đặng Quốc Vương |
| **Trạng thái** | **DONE** — đã phê duyệt |
| **Customer Profile** | [Customer 360 Model](customer_360_model.md) |
| **Feature Contract** | [Customer Feature Dataset Contract](../minh/feature_dataset_contract.md) |
| **Business Definition** | [Business Definition](../minh/business_definition.md) |

## 1. Phạm vi review

Review này đối chiếu Customer Profile, Customer Feature Dataset và Business Definition. Task chỉ xác nhận tính nhất quán của schema/công thức; không triển khai lại pipeline hoặc metric code.

## 2. Grain và quan hệ

| Nội dung | Kết quả |
|---|---|
| Customer Profile grain | Một dòng cho mỗi `customer_id` hợp lệ |
| Feature Dataset grain | Một dòng cho mỗi `(customer_id, as_of_date)` |
| Logical key | `(customer_id, as_of_date)` |
| Quan hệ | `CustomerProfile.customer_id = Feature.customer_id` |
| Customer không có Booking | Vẫn có Profile và Feature row |

Kết luận: grain, logical key và quan hệ giữa hai dataset nhất quán.

## 3. Schema review

### Customer Profile

Schema tại `customer_360_model.md` có đủ:

```text
customer_id, name, email, phone, gender,
birthday, nationality, created_at, updated_at
```

`customer_id`, `created_at` và `updated_at` không nullable. Các field profile tùy chọn giữ `null` theo contract/validation policy.

### Customer Feature Dataset

Schema tại `feature_dataset_contract.md` có đủ:

```text
customer_id
booking_count
total_revenue
avg_spending
first_booking_date
last_booking_date
favorite_hotel_id
favorite_location
as_of_date
data_version
```

`booking_count` và `total_revenue` mặc định `0`; các metric không xác định trả `null`. `data_version` chính thức của Sprint 1 là `"sprint1"`.

Kết luận: tên field, kiểu logic, nullable/default và output boundary nhất quán sau khi áp dụng các quyết định bên dưới.

## 4. Quyết định công thức đã review

| Metric | Scope/công thức đã chốt |
|---|---|
| `booking_count` | `confirmed` hoặc `completed`, `booking_date <= as_of_date`, đếm `DISTINCT booking.id` |
| `first_booking_date` | `MIN(booking_date)` trên Booking Count Scope |
| `last_booking_date` | `MAX(booking_date)` trên Booking Count Scope |
| `favorite_hotel_id` | Booking `completed`, xếp theo count, hòa chọn `MIN(hotel_id)` |
| `total_revenue` | Transaction `paid`, trước biên UTC ngày kế tiếp, USD, Booking tồn tại và không `cancelled` |
| `avg_spending` | `total_revenue / COUNT(DISTINCT booking_id có Transaction paid hợp lệ)` |
| `days_since_last_booking` | `as_of_date - last_booking_date` |
| `favorite_location` | `Hotel.city` của `favorite_hotel_id` |

Booking `pending` và `cancelled` không tính `booking_count`. Transaction `pending`, `failed`, `refunded`, non-USD, orphan hoặc thuộc Booking `cancelled` không tính revenue.

## 5. Các finding đã xử lý

| Finding | Resolution | Trạng thái |
|---|---|---|
| `avg_spending` khác mẫu số giữa Business Definition và Feature Contract | Dùng số `booking_id` phân biệt có Transaction `paid` hợp lệ | Resolved |
| Chưa rõ Transaction thuộc Booking `cancelled` | Loại khỏi revenue, ghi Data Quality Issue | Resolved |
| Chưa rõ biên `as_of_date` của Transaction | Dùng `created_at < 00:00 UTC` ngày kế tiếp | Resolved |
| `data_version` khác giữa contract và code | Contract chính thức là `"sprint1"`; code cần cập nhật | Resolved as contract, implementation pending |
| Tài liệu cũ dùng Booking `total_amount` cho revenue | Đổi nguồn chính thức sang Transaction `paid` | Resolved as contract, implementation pending |

## 6. Implementation gaps

Các gap này không chặn việc review contract nhưng phải xử lý trước `S1-DATA-04`/production:

- `run_sprint1()` chưa gọi `client.transactions()`.
- Manifest chưa khai báo `/transactions`.
- `build_feature_dataset()` chưa nhận Transaction input.
- `compute_customer_metrics()` vẫn lọc theo `check_in` và tính revenue từ `Booking.total_amount`.
- `data_version` trong code vẫn là `sprint1-draft-v0.1`.
- Transaction validation, orphan/cancelled parent và non-USD quarantine chưa triển khai.
- `docs/metric_definitions.md` đã trỏ về Business Definition mới; code vẫn cần đồng bộ.

Handoff: `S1-DATA-04` cập nhật pipeline/dataset; `S1-DATA-05` cập nhật Data Quality Report; `S1-ANL-03` đối soát giá trị kỳ vọng với output hệ thống.

## 7. Evidence

- Customer Profile có mapping source → output và test mapping đầy đủ.
- Customer không có Booking vẫn có Feature row với `booking_count = 0` và metric không xác định là `null`.
- Feature Contract có schema, scope, công thức, default và boundary cases.
- Business Definition và metric detail documents cùng dùng các scope đã chốt.
- Full test suite hiện tại: `15 passed`.

## 8. Kết luận

Customer Model và Feature Dataset Contract đã nhất quán về schema, grain, logical key, null/default và công thức nghiệp vụ. Task đã được phê duyệt và chuyển `DONE`; không mở rộng Task này để triển khai `canonical_customers()`, Transaction ingestion hoặc metric pipeline.
