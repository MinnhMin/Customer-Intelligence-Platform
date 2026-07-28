# Business Definition Document (KPI Definition)

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Định nghĩa Business Metrics |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương |
| **Trạng thái** | **ĐÃ CHỐT** — implementation và test cần đồng bộ |
| **Phụ thuộc** | [Booking/Transaction Scope](valid_booking_scope.md) · [Total Booking](total_booking.md) · [Total Revenue](total_revenue.md) · [First/Last Booking Date](first_last_booking_date.md) · [Favorite Hotel](favorite_hotel.md) |

Tài liệu này là single source of truth cho Business Metrics Sprint 1.

## 1. Phạm vi dữ liệu

Không dùng một tập `Valid Booking` chung cho mọi metric.

<!-- [Review Vương] Paid Transaction Scope: #4 biên UTC cho created_at; #1 booking_id phải trỏ Booking tồn tại/không cancelled -->

```text
Booking Count Scope
    = status ∈ {confirmed, completed}
      AND booking_date <= as_of_date

Completed Booking Scope
    = status = completed
      AND booking_date <= as_of_date

Paid Transaction Scope
    = status = paid
      AND created_at < 00:00:00 UTC ngày kế tiếp as_of_date
      AND currency = USD
      AND booking_id trỏ tới Booking tồn tại, không cancelled
```

## 2. Business Metrics

| Metric | Nguồn/phạm vi | Công thức | Không có dữ liệu |
|---|---|---|---|
| `booking_count` | Booking Count Scope | `COUNT(DISTINCT booking.id)` | `0` |
| `total_revenue` | Paid Transaction Scope | `SUM(Transaction.amount)` | `0 USD` |
| `first_booking_date` | Booking Count Scope | `MIN(booking_date)` | `null` |
| `last_booking_date` | Booking Count Scope | `MAX(booking_date)` | `null` |
| `favorite_hotel_id` | Completed Booking Scope | Hotel có count lớn nhất; hòa chọn `MIN(hotel_id)` | `null` |

Feature dẫn xuất:

<!-- [Review Vương] #2 mẫu số avg_spending chỉ tính Booking completed có Transaction paid hợp lệ -->

```text
days_since_last_booking
    = as_of_date - last_booking_date

avg_spending
    = total_revenue
      / COUNT(DISTINCT Booking.id completed có Transaction paid hợp lệ)

favorite_location
    = Hotel.city của favorite_hotel_id
```

`days_since_last_booking` và `avg_spending` trả `null` khi không có mẫu số/ngày phù hợp.

## 3. Quyết định đã chốt

<!-- [Review Vương] bổ sung quyết định #7 (referential), #8 (mốc UTC), #9 (mẫu số avg_spending); row #7 bỏ shorthand "ghi DQ" để biz_def thuần business rule -->

| # | Quyết định | Kết quả |
|---:|---|---|
| 1 | Booking status được đếm | Chỉ `confirmed`, `completed`; loại `pending`, `cancelled` |
| 2 | Nguồn revenue | `Transaction.amount` với status `paid` |
| 3 | Currency Sprint 1 | Chỉ `USD`; không quy đổi tỷ giá |
| 4 | First/Last date | Dùng `booking_date` |
| 5 | Favorite Hotel | Chỉ Booking `completed`, xếp theo count, hòa chọn `MIN(hotel_id)` |
| 6 | Loyalty | Hoãn sang Sprint 2; không đặt threshold Sprint 1 |
| 7 | Transaction hợp lệ | Phải trỏ tới Booking tồn tại, không `cancelled`; orphan/hủy → loại khỏi revenue |
| 8 | Mốc thời gian revenue | `created_at < 00:00:00 UTC` ngày kế tiếp `as_of_date` (biên UTC) |
| 9 | Mẫu số `avg_spending` | Chỉ Booking `completed` có ≥1 Transaction `paid` hợp lệ |

## 4. Ví dụ tính thủ công

Giả sử `as_of_date = 27/07/2026`.

Booking của Customer M:

| Booking | Status | Booking date | Hotel |
|---:|---|---|---:|
| 501 | `completed` | 01/03/2026 | 10 |
| 502 | `completed` | 15/05/2026 | 10 |
| 503 | `confirmed` | 15/07/2026 | 5 |
| 504 | `cancelled` | 05/02/2026 | 5 |
| 505 | `pending` | 25/07/2026 | 7 |

Transaction:

| Transaction | Booking | Status | Amount | Currency |
|---:|---:|---|---:|---|
| 901 | 501 | `paid` | 200.00 | USD |
| 902 | 502 | `paid` | 120.00 | USD |
| 903 | 504 | `refunded` | 50.00 | USD |

Kết quả:

```text
booking_count           = 3
total_revenue           = 320.00 USD
first_booking_date      = 01/03/2026
last_booking_date       = 15/07/2026
days_since_last_booking = 12
avg_spending            = 320 / 2 = 160.00 USD
favorite_hotel_id       = 10
```

## 5. Câu hỏi nghiệp vụ

| Câu hỏi | Metric trả lời |
|---|---|
| Khách hàng là ai? | Customer Profile (`S1-C360-02`) |
| Đã từng đặt phòng chưa? | `booking_count > 0` |
| Hay đến khách sạn nào? | `favorite_hotel_id`, `favorite_location` |
| Tổng doanh thu thực thu? | `total_revenue` |
| Lần đặt gần nhất? | `last_booking_date`, `days_since_last_booking` |
| Có phải khách hàng thân thiết không? | Hoãn sang Sprint 2 |

## 6. Implementation Gap

`src/customer_intelligence/customer360/metrics.py` hiện vẫn dùng rule draft cũ: lọc theo `check_in`, tính revenue từ `Booking.total_amount` và chưa đọc Transaction. Code phải được cập nhật ở task triển khai trước khi coi metric là production-ready.

## 7. Tiêu chí nghiệm thu

- [x] Mỗi metric có nguồn, công thức và default rõ ràng.
- [x] Booking status và `as_of_date` được định nghĩa.
- [x] Revenue dùng Transaction `paid` và USD, trỏ Booking hợp lệ, mốc thời gian theo biên UTC.
- [x] First/Last dùng `booking_date`.
- [x] Favorite Hotel chỉ dùng Booking `completed`.
- [x] Có ví dụ tính thủ công.
- [x] Lead đã chốt các quyết định nghiệp vụ.
- [ ] Implementation và test khớp tài liệu.
