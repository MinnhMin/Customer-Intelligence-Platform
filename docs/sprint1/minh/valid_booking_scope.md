# Quy tắc phạm vi Booking và Transaction

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Định nghĩa Business Metrics |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương |
| **Trạng thái** | **ĐÃ CHỐT** — implementation và test cần đồng bộ |

Không dùng một tập `Valid Booking` chung cho mọi metric. Mỗi metric dùng phạm vi phù hợp với ý nghĩa nghiệp vụ.

## 1. Booking Count Scope

```text
status ∈ {confirmed, completed}
AND booking_date <= as_of_date
```

- `confirmed`: đã xác nhận, được tính là một lần đặt phòng.
- `completed`: đã hoàn tất, được tính là một lần đặt phòng.
- `pending`: chưa được xác nhận, không tính.
- `cancelled`: đã hủy, không tính.
- Booking có `booking_date` sau `as_of_date` không tính trong snapshot.

Phạm vi này dùng cho `booking_count`, `first_booking_date` và `last_booking_date`.

## 2. Completed Booking Scope

```text
status = completed
AND booking_date <= as_of_date
```

Phạm vi này dùng cho `favorite_hotel_id`. Booking `completed` phản ánh nơi khách đã hoàn tất lưu trú; `pending` và `confirmed` không được dùng để xác định khách sạn yêu thích.

## 3. Paid Transaction Scope

```text
status = paid
AND created_at < 00:00:00 UTC+07:00 ngày kế tiếp as_of_date
AND currency = "USD"
AND booking_id trỏ tới Booking tồn tại, không ở trạng thái cancelled
```

Phạm vi này dùng cho `total_revenue` và `avg_spending`. Phạm vi chỉ áp dụng trên Transaction đã vượt qua validation: `amount` phải parse được thành `Decimal` và không âm; `amount = 0` hợp lệ; `created_at` phải có timezone offset. Transaction không đạt validation bị loại khỏi metric và ghi nhận Data Quality Issue.

- `pending`, `failed` và `refunded` không được cộng.
- Transaction gắn với Booking qua `booking_id`, sau đó gắn với Customer qua `Booking.customer_id`.
- Transaction orphan (`booking_id` không map được Booking) hoặc có Booking cha `cancelled`: không tính revenue và phải ghi nhận Data Quality Issue.
- Trong cùng một input snapshot, `transaction.id` trùng có cùng đóng góp metric chỉ tính một lần; nếu đóng góp metric xung đột thì cách ly toàn bộ ID. Cả hai trường hợp đều ghi nhận Data Quality Issue và không tự chọn record theo `updated_at`.
- `as_of_date` là ngày Việt Nam; chỉ nhận Transaction có `created_at` trước `00:00:00 UTC+07:00` của ngày kế tiếp `as_of_date`.
- Ví dụ `as_of_date = 2026-07-23`: cutoff là `2026-07-24T00:00:00+07:00 = 2026-07-23T17:00:00Z`.
- Với contract hiện tại, `refunded` là trạng thái giao dịch và không cộng âm; không tự suy diễn lịch sử `paid` nếu API không trả event tương ứng.
- Currency khác `USD` bị loại khỏi metric và ghi nhận Data Quality Issue.

## 4. As-of Date

`as_of_date` là ngày chốt của mỗi lần chạy pipeline. Dùng `booking_date` cho các metric đặt phòng và `Transaction.created_at` cho revenue. Dữ liệu sau mốc chốt không được tính.

## 5. Bảng phân loại

| Status | Booking Count Scope | Completed Booking Scope | Paid Transaction Scope |
|---|:---:|:---:|:---:|
| `pending` | Không | Không | Không |
| `confirmed` | Có | Không | Không |
| `completed` | Có | Có | Không áp dụng |
| `cancelled` | Không | Không | Không áp dụng |

## 6. Tiêu chí nghiệm thu

- [x] Phạm vi được tách theo từng metric.
- [x] Cả bốn Booking status được phân loại.
- [x] Mốc `as_of_date` và field thời gian được xác định.
- [x] Transaction status và currency được xác định cho revenue.
- [x] Lead đã phê duyệt.
