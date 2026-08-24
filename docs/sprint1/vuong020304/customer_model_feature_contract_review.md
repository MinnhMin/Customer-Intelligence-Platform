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
| `avg_spending` | `total_revenue / COUNT(DISTINCT booking_id có Transaction paid hợp lệ)`, làm tròn 2 chữ số `ROUND_HALF_UP` |
| `days_since_last_booking` | `as_of_date - last_booking_date` |
| `favorite_location` | `Hotel.city` của `favorite_hotel_id` |

Booking `pending` và `cancelled` không tính `booking_count`. Transaction `pending`, `failed`, `refunded`, non-USD, orphan hoặc thuộc Booking `cancelled` không tính revenue.

Booking Count Scope và Paid Transaction Scope độc lập: Booking tương lai có thể
không được đếm nhưng Transaction `paid` trước cutoff vẫn đóng góp revenue. Vì
vậy `booking_count = 0` không có nghĩa Customer chưa từng đặt phòng.

## 5. Các finding đã xử lý

| Finding | Resolution | Trạng thái |
|---|---|---|
| `avg_spending` khác mẫu số giữa Business Definition và Feature Contract | Dùng số `booking_id` phân biệt có Transaction `paid` hợp lệ | Resolved |
| Chưa rõ Transaction thuộc Booking `cancelled` | Loại khỏi revenue, ghi Data Quality Issue | Resolved |
| Chưa rõ biên `as_of_date` của Transaction | Dùng `created_at < 00:00 UTC` ngày kế tiếp | Resolved |
| `data_version` khác giữa contract và code | Sprint 1 dùng `"sprint1"` | Resolved |
| Tài liệu cũ dùng Booking `total_amount` cho revenue | Đổi nguồn chính thức sang Transaction `paid` | Resolved |

## 6. Implementation

Các gap lịch sử ở review này đã được đóng bởi `S1-DATA-04`/`S1-DATA-05`:

- `run_sprint1()` gọi cả bốn API và manifest ghi `/transactions`.
- Feature Dataset nhận Transaction đã qua validation; revenue không dùng `Booking.total_amount`.
- Booking orphan/cancelled parent, non-USD và Transaction invalid được quarantine và ghi Data Quality Report.
- `data_version` của Sprint 1 là `"sprint1"`.
- `S1-ANL-03` đối soát feature output với metric expectation, gồm rounding và Booking tương lai đã thanh toán.

## 7. Evidence

- Customer Profile có mapping source → output và test mapping đầy đủ.
- Customer không có Booking vẫn có Feature row với `booking_count = 0` và metric không xác định là `null`.
- Feature Contract có schema, scope, công thức, default và boundary cases.
- Business Definition và metric detail documents cùng dùng các scope đã chốt.
- Full test suite và bằng chứng kiểm tra metric được cập nhật tại `S1-ANL-03`.

## 8. Kết luận

Customer Model và Feature Dataset Contract đã nhất quán về schema, grain, logical key, null/default và công thức nghiệp vụ. Task đã được phê duyệt và chuyển `DONE`; không mở rộng Task này sang feature Sprint 2 như `future_booking_count`.
