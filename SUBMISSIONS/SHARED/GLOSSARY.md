# Glossary

- [x] **`Customer`** — Một cá nhân được định danh duy nhất qua email hoặc số điện thoại đã chuẩn hóa. Một Customer có thể có nhiều `Booking/Stay` và nhiều `Interaction` qua thời gian. Khách đến từ OTA mà không có email/SĐT khớp được coi là "unresolved" — nằm ngoài phạm vi POC (xem Assumptions).
- [x] **`Item`** — Sản phẩm/dịch vụ có thể được gợi ý cho khách: loại phòng, gói spa, đặt bàn nhà hàng, tour/hoạt động, gói nâng hạng phòng.
- [x] **`Interaction`** — Một hành động cụ thể của Customer liên quan tới Item, có timestamp: booking, check-in/check-out, chi tiêu tại POS (spa/nhà hàng), tìm kiếm/click trên web-app, đánh giá sau lưu trú.
- [x] **`Feature`** — Một thuộc tính định lượng hoặc định tính, tính toán từ lịch sử Interaction của một Customer **tính đến một thời điểm xác định** (as-of date). Ví dụ: số ngày kể từ lần ở gần nhất, chi tiêu trung bình mỗi lần ở.
- [x] **`Segment`** — Một nhóm Customer có đặc điểm hành vi tương đồng, được gán bằng rule cố định hoặc bằng clustering, dùng để cá nhân hóa gợi ý và chiến dịch marketing. Segment phải diễn giải được (không chỉ là nhãn số của cluster).
- [x] **`Context`** — Thông tin hoàn cảnh tại thời điểm tạo gợi ý, không thuộc về hồ sơ khách cố định: mùa/tháng, ngày trong tuần, số ngày còn lại trước check-in, mục đích chuyến đi (công tác/gia đình/cặp đôi) nếu suy luận được.

> Bản nháp theo hiểu của Toàn dựa trên brief — cần Minh và Vương review và thống nhất trước khi dùng làm input cho A-01/D-02/R-01.
