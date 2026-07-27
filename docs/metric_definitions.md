# Metric Definitions

Business definition chính thức nằm tại [`docs/sprint1/minh/business_definition.md`](sprint1/minh/business_definition.md).

- `booking_count`: số `booking.id` duy nhất có status `confirmed` hoặc `completed` và `booking_date <= as_of_date`.
- `total_revenue`: tổng `Transaction.amount` có status `paid`, `created_at <= as_of_date` và `currency = USD`.
- `avg_spending`: `total_revenue` chia số `booking_id` duy nhất có Transaction `paid` hợp lệ; không có mẫu số trả `null`.
- `first_booking_date`: `MIN(booking_date)` trên cùng phạm vi với `booking_count`.
- `last_booking_date`: `MAX(booking_date)` trên cùng phạm vi với `booking_count`.
- `days_since_last_booking`: số ngày từ `last_booking_date` đến `as_of_date`; không có booking trả `null`.
- `favorite_hotel_id`: hotel có nhiều Booking `completed` nhất; hòa chọn `MIN(hotel_id)`.
- `favorite_location`: `Hotel.city` của `favorite_hotel_id`; không ánh xạ được trả `null` và ghi Data Quality Issue.

Implementation trong `customer360/metrics.py` chưa đồng bộ hoàn toàn với các định nghĩa này.
