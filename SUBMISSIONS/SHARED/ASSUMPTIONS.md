# Assumptions & Constraints

## Giả định về use case
- [x] Use case duy nhất cho giai đoạn research: gợi ý dịch vụ trước check-in (xem [USE_CASE.md](USE_CASE.md)).
- [x] Một khách hàng được định danh theo email hoặc SĐT chuẩn hóa; khách chỉ đến từ OTA không khớp được email/SĐT thì coi là "chưa định danh", nằm ngoài phạm vi POC.

## Giả định về dữ liệu
- [x] Chưa xác nhận có dữ liệu PMS thật — giả định dùng **dataset mẫu công khai** (hotel booking demand dataset hoặc tương đương) để chứng minh pipeline, thay thế bằng dữ liệu thật khi có quyền truy cập.
- [x] Cần tối thiểu 6-12 tháng lịch sử booking/stay trên mỗi khách để tính RFM và feature hành vi có ý nghĩa; khách mới/1 lần ở xử lý riêng bằng rule mặc định (cold start).
- [x] Dữ liệu POS (spa/nhà hàng) giả định **chưa gắn ID khách hàng** một cách đáng tin cậy ở nhiều hệ thống thật — nếu dataset mẫu không có, phần ancillary spend sẽ để giả lập/note rõ là giả định.

## Giới hạn giai đoạn research & POC
- [x] Không giải quyết identity resolution qua kênh OTA (Agoda, Booking.com...).
- [x] Không dùng collaborative filtering / deep learning — dữ liệu interaction chưa đủ lớn và đủ dày.
- [x] Không tích hợp real-time đa hệ thống, đa chi nhánh.
- [x] Chưa tích hợp chương trình loyalty/thành viên (chưa xác nhận có tồn tại).

## Câu hỏi chưa có câu trả lời và owner
| Câu hỏi | Owner | Trạng thái |
|---|---|---|
| Có dữ liệu PMS/booking thật để dùng không, ai cấp quyền? | Minh | Chưa xác định |
| Mục tiêu kinh doanh ưu tiên số 1 là gì (doanh thu phi phòng / direct booking / repeat booking)? | Cả team + stakeholder | Chưa xác định |
| Đã có chương trình loyalty/thành viên chưa? | Minh | Chưa xác định |
| Nếu không có dữ liệu thật kịp thời, có chấp nhận dataset mẫu để chứng minh pipeline không? | Cả team + stakeholder | Chưa xác định |

> Bản nháp của Toàn dựa trên brief — cần đối chiếu với Minh (đặc biệt phần dữ liệu PMS/POS thật) và Vương trước khi chốt Sprint 0.
