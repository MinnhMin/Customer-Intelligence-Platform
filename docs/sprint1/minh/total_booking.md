# Định nghĩa metric Total Booking

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Total Booking |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương |
| **Trạng thái** | **ĐÃ CHỐT** — implementation và test đã đồng bộ |

## Định nghĩa

`booking_count` là số `booking.id` duy nhất của một Customer thuộc Booking Count Scope:

```text
status ∈ {confirmed, completed}
AND booking_date <= as_of_date
```

Booking `pending`, `cancelled` hoặc có `booking_date` sau `as_of_date` không được tính.

```text
booking_count = COUNT(DISTINCT booking.id)
```

| Thuộc tính | Giá trị |
|---|---|
| Kiểu dữ liệu | Integer |
| Đơn vị | Lần đặt phòng |
| Không có booking hợp lệ | `0` |

Nếu nhiều record có cùng `booking.id`, đó là Data Quality Issue; không tự đổi công thức metric để che lỗi.

## Ví dụ

Với `as_of_date = 27/07/2026`:

| Booking | Status | Booking date | Tính? |
|---:|---|---|:---:|
| 101 | `completed` | 10/06/2026 | Có |
| 102 | `confirmed` | 20/07/2026 | Có |
| 103 | `cancelled` | 15/06/2026 | Không |
| 104 | `pending` | 05/07/2026 | Không |

Kết quả: `booking_count = 2`.

## Quan hệ

- `first_booking_date` và `last_booking_date` dùng cùng Booking Count Scope.
- `favorite_hotel_id` dùng Completed Booking Scope, không dùng toàn bộ Booking Count Scope.
- `total_revenue` dùng Paid Transaction Scope, không lấy từ `Booking.total_amount`.
- Booking Count Scope độc lập với Paid Transaction Scope. Booking có
  `booking_date > as_of_date` không tăng `booking_count`, nhưng Transaction
  `paid` trước cutoff của Booking đó vẫn có thể đóng góp revenue nếu Booking
  tồn tại, không `cancelled` và qua referential check.

## Tiêu chí nghiệm thu

- [x] Status và `booking_date <= as_of_date` được định nghĩa.
- [x] Công thức đếm theo `booking.id` duy nhất được định nghĩa.
- [x] Giá trị không có booking là `0`.
- [x] Lead đã phê duyệt.
