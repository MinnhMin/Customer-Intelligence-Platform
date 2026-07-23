# Metric Definitions

> **Trạng thái:** Draft để khung source chạy và kiểm thử được. Team B phải review với nghiệp vụ trước khi dùng làm công thức production.

- `booking_count`: số booking của customer không có trạng thái `cancelled`.
- `total_revenue`: tổng `booking.total_amount` của booking có trạng thái `completed`.
- `avg_spending`: `total_revenue / booking_count` khi `booking_count > 0`, nếu không là `null`.
- `first_booking_date`: ngày `check_in` nhỏ nhất của booking hợp lệ.
- `last_booking_date`: ngày `check_out` lớn nhất của booking hợp lệ.
- `days_since_last_booking`: số ngày từ `as_of_date` đến `last_booking_date`.
- `favorite_hotel`: hotel xuất hiện nhiều nhất; nếu hòa, chọn `hotel_id` nhỏ hơn để tất định.
