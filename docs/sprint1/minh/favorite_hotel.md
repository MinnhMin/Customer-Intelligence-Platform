# Định nghĩa metric Favorite Hotel

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Favorite Hotel |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương |
| **Trạng thái** | **ĐÃ CHỐT** — implementation và test cần đồng bộ |

## Định nghĩa

`favorite_hotel_id` là hotel có số booking `completed` nhiều nhất của Customer:

```text
status = completed
AND booking_date <= as_of_date
```

Xếp hạng theo số lượng booking, không theo doanh thu. Nếu hòa, chọn `MIN(hotel_id)`.

```text
favorite_hotel_id
    = hotel_id có COUNT(Booking.completed) lớn nhất
```

Nếu Customer không có Booking `completed` hợp lệ, trả `null`.

`favorite_location` được dẫn xuất từ `Hotel.city` của `favorite_hotel_id`. Nếu hotel không tồn tại, trả `favorite_hotel_id` theo booking nhưng ghi Data Quality Issue và `favorite_location = null`.

## Ví dụ

| Booking | Status | Hotel | Tính? |
|---:|---|---:|:---:|
| 401 | `completed` | 10 | Có |
| 402 | `completed` | 10 | Có |
| 403 | `completed` | 5 | Có |
| 404 | `confirmed` | 5 | Không |
| 405 | `cancelled` | 5 | Không |

Hotel `10` có 2 booking completed, hotel `5` có 1; kết quả là `favorite_hotel_id = 10`.

Nếu hotel `10` và `5` cùng có 2 booking completed, kết quả là `favorite_hotel_id = 5`.

## Tiêu chí nghiệm thu

- [x] Chỉ dùng Booking `completed`.
- [x] Xếp hạng theo số lượng booking.
- [x] Hòa chọn `MIN(hotel_id)`.
- [x] Không có booking completed trả `null`.
- [x] `favorite_location` lấy từ `Hotel.city`.
- [x] Lead đã phê duyệt.
