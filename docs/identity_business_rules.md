# Identity Business Rules

- Giữ `Customer.id` của Team A làm canonical customer ID.
- Chuẩn hóa email bằng trim và lowercase.
- Chuẩn hóa phone bằng cách loại khoảng trắng/ký tự định dạng.
- Nếu cùng ID xuất hiện nhiều lần, giữ bản ghi đầu tiên và ghi nhận duplicate để review.
- Không tự hợp nhất khác ID chỉ vì email hoặc phone giống nhau khi Team A chưa phê duyệt rule.
