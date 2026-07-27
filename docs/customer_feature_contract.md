# Customer Feature Dataset Contract

Tối thiểu:

```text
customer_id
booking_count
total_revenue
avg_spending
first_booking_date
last_booking_date
days_since_last_booking
favorite_hotel_id
favorite_location
as_of_date
data_version
```

Mỗi dòng gắn với `customer_id` và `as_of_date` của lần chạy. Các field thiếu dữ liệu trả `null`, không tự suy diễn.
