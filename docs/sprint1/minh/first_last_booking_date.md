# Định nghĩa metric First / Last Booking Date

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — First / Last Booking Date |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương |
| **Trạng thái** | **ĐÃ CHỐT** — implementation và test cần đồng bộ |

## Định nghĩa

Hai metric dùng ngày khách thực hiện booking, không dùng ngày nhận phòng:

```text
first_booking_date = MIN(booking_date)
last_booking_date  = MAX(booking_date)
```

Tập áp dụng:

```text
status ∈ {confirmed, completed}
AND booking_date <= as_of_date
```

Booking `pending` và `cancelled` không được tính.

| Metric | Kiểu | Không có booking hợp lệ |
|---|---|---|
| `first_booking_date` | Date | `null` |
| `last_booking_date` | Date | `null` |
| `days_since_last_booking` | Integer | `null` |

## As-of date

`as_of_date` là ngày chốt của lần chạy pipeline. `days_since_last_booking` được tính:

```text
days_since_last_booking = as_of_date - last_booking_date
```

Nếu `last_booking_date` là `null`, kết quả là `null`.

## Ví dụ

Với `as_of_date = 27/07/2026`:

| Booking | Status | Booking date | Tính? |
|---:|---|---|:---:|
| 301 | `completed` | 01/03/2026 | Có |
| 302 | `confirmed` | 15/07/2026 | Có |
| 303 | `cancelled` | 05/02/2026 | Không |
| 304 | `pending` | 25/07/2026 | Không |

```text
first_booking_date       = 01/03/2026
last_booking_date        = 15/07/2026
days_since_last_booking  = 12
```

## Tiêu chí nghiệm thu

- [x] Dùng `booking_date` cho cả first và last.
- [x] Dùng Booking Count Scope.
- [x] Không có booking hợp lệ trả `null`.
- [x] `as_of_date` và `days_since_last_booking` được định nghĩa.
- [x] Lead đã phê duyệt.
