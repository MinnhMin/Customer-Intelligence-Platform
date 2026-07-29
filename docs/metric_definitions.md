# Metric Definitions

Business Definition chính thức nằm tại [`docs/sprint1/minh/business_definition.md`](sprint1/minh/business_definition.md). Customer Dictionary và cách đọc kiểu JSON nằm tại [`docs/customer_dictionary.md`](customer_dictionary.md).

- `booking_count`: số `booking.id` duy nhất có status `confirmed` hoặc `completed` và `booking_date <= as_of_date`.
- `total_revenue`: tổng `Transaction.amount` có status `paid`, `created_at < 00:00:00 UTC+07:00` ngày kế tiếp `as_of_date` (ngày Việt Nam), `currency = USD` và `booking_id` trỏ tới Booking đã vượt qua referential check, không `cancelled`.
- `avg_spending`: `total_revenue` chia số `booking_id` duy nhất có Transaction `paid` hợp lệ, làm tròn 2 chữ số thập phân `ROUND_HALF_UP` (quyết định #14); không có mẫu số trả `null`.
- `first_booking_date`: `MIN(booking_date)` trên cùng phạm vi với `booking_count`.
- `last_booking_date`: `MAX(booking_date)` trên cùng phạm vi với `booking_count`.
- `days_since_last_booking`: số ngày từ `last_booking_date` đến `as_of_date`; không có booking trả `null`.
- `favorite_hotel_id`: hotel có nhiều `DISTINCT booking.id` completed nhất; hòa chọn `MIN(hotel_id)`.
- `favorite_location`: `Hotel.city` của `favorite_hotel_id` sau chuẩn hóa (Sprint 1: chỉ `trim`, giữ dấu và hoa/thường); không ánh xạ được hoặc `city` rỗng trả `null` và ghi Data Quality Issue.

`total_revenue` và `avg_spending` dùng Decimal trong pipeline và xuất JSON dạng string để giữ precision. `Transaction.created_at` không có timezone offset bị quarantine và ghi Data Quality Issue.

Booking Count Scope và Paid Transaction Scope độc lập. Booking tương lai có thể
không tăng `booking_count` nhưng Transaction `paid` trước cutoff của Booking đó
vẫn đóng góp revenue; `booking_count = 0` không có nghĩa Customer chưa từng đặt
phòng.
