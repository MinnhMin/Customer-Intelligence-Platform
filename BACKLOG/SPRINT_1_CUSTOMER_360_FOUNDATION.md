# Sprint 1: Customer 360 Foundation

**Tài liệu Sprint nguồn:** [Team B Customer Intelligent Platform - Sprint 1](../docs/Team_B_Customer_Intelligent_Platform_Sprint_1.docx)

## Khung Sprint

- **Thời lượng:** 2 tuần
- **Trưởng nhóm chịu trách nhiệm:** Cao Đặng Quốc Vương, Customer Intelligence Lead
- **Mục tiêu Sprint:** Xây dựng Customer 360 Foundation từ dữ liệu Team A: hiểu các contract và Data Dictionary, hợp nhất Customer Profile, định nghĩa các Customer Metrics, và xuất Customer Dataset cùng Customer Feature Dataset có chất lượng đủ để Sprint 2 sử dụng.
- **Kết quả cần đạt:** Một người khác có thể lấy dữ liệu qua API, truy ra Customer Profile thống nhất, kiểm tra metrics và feature của khách hàng, xem Data Quality Report, và giải thích được các Business Rule liên quan.
- **Quy ước trạng thái:** Task bắt buộc bắt đầu ở `BACKLOG`; chỉ chuyển sang `TODO` khi phụ thuộc và đầu vào đã sẵn sàng.

### Phạm vi

- Phân tích Customer, Booking và Hotel API cùng Data Dictionary của Team A.
- Tích hợp dữ liệu qua API, làm sạch, chuẩn hóa và kiểm tra referential consistency.
- Thiết kế Customer 360 model và unified Customer Profile.
- Định nghĩa Customer Metrics: booking count, total revenue, first/last booking date và favorite hotel.
- Sinh Customer Dataset gồm các dòng hồ sơ/identity canonical và Customer Feature Dataset gồm các metrics/features dẫn xuất để Sprint 2 sử dụng; các use case Machine Learning sau này chỉ là bối cảnh, không thuộc Sprint 1.
- Câu hỏi kinh doanh trong Sprint Book “Có phải khách hàng thân thiết không?” chưa có signal/rule tường minh từ các field bắt buộc của Sprint 1; signal loyalty được ghi nhận là chưa có dữ liệu và deferred sang Customer Score/Segmentation của Sprint 2, không tự đặt threshold production trong Sprint 1.
- Viết Customer Dictionary, Business Definition, Data Quality Report và README.

### Ngoài phạm vi

- Recommendation ở các Sprint sau, không phải sản phẩm bàn giao của Sprint 1.
- Dashboard ở các Sprint sau, không phải sản phẩm bàn giao của Sprint 1.
- AI models hoặc bất kỳ mô hình machine learning nào; đây chỉ là bối cảnh sử dụng dữ liệu về sau.
- Truy cập trực tiếp database của Team A.

## Kiến trúc mục tiêu

```text
Team A Enterprise Data Platform
    -> Customer / Booking / Hotel APIs
    -> Customer Profile + Customer Dataset (canonical profile/identity rows)
    -> Customer Metrics
    -> Customer Feature Dataset (derived metrics/features consumed by Sprint 2)
    -> Sprint 2 Segmentation & Insight Engine
```

Team B chỉ tiêu thụ dữ liệu Team A qua API. Không được truy cập trực tiếp database Team A và không được hardcode dữ liệu nguồn. Customer Dataset là tập các dòng hồ sơ/identity canonical, một dòng cho mỗi Customer được chấp nhận; Customer Feature Dataset là tập metrics/features dẫn xuất từ Customer, Booking và Hotel, được thiết kế để Sprint 2 sử dụng. Các Business Rule phải tồn tại trong tài liệu, giải thích được và đồng nhất với logic tạo dataset.

## Đầu vào bắt buộc

| Đầu vào | Nguồn | Mục đích sử dụng bắt buộc |
|---|---|---|
| Customer API contract và dữ liệu response | Team A, `GET /customers` | Các field identity và profile của Customer |
| Booking API contract và dữ liệu response | Team A, `GET /bookings` | Booking count, revenue và booking dates |
| Hotel API contract và dữ liệu response | Team A Hotel API | Kiểm tra favorite hotel và tham chiếu hotel |
| Data Dictionary của Team A | Team A | Ý nghĩa field, kiểu dữ liệu, khả năng null và giả định quan hệ |
| Ví dụ customer đại diện | Team A hoặc fixture đã thống nhất | Kiểm tra metric và identity |

## Backlog task

Mỗi task có đúng một người phụ trách chịu trách nhiệm chính. Người review được liệt kê riêng và không thay thế người phụ trách. Tiêu chí nghiệm thu là các kiểm tra có thể quan sát, không phải mô tả hoạt động.

### Customer 360

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S1-C360-01` | Phân tích các API contract và Data Dictionary của Team A cho dữ liệu Customer, Booking và Hotel. | Cao Đặng Quốc Vương | P0 | API contract của Team A, `GET /customers`, `GET /bookings`, Hotel API và Data Dictionary | Phân tích API/Data Dictionary kèm sơ đồ field và ghi chú quan hệ | Tài liệu ghi rõ endpoint, field request/response, kiểu dữ liệu, khả năng null, khóa identity và quan hệ Customer-to-Booking-to-Hotel; ghi lại các câu hỏi còn bỏ ngỏ về contract và xác nhận tích hợp chỉ sử dụng API. | BACKLOG |
| `S1-C360-02` | Thiết kế model Customer 360 và Customer Profile thống nhất. | Cao Đặng Quốc Vương | P0 | `S1-C360-01` | Model Customer 360 và schema Customer Profile | Profile chứa `customer_id`, name, email, phone, gender và birthday; schema nêu kiểu field, field nguồn, cách xử lý null và quan hệ với Customer Metrics; ít nhất một bản ghi nguồn đại diện có thể được ánh xạ vào profile thống nhất mà không làm mất canonical customer ID. | BACKLOG |
| `S1-C360-03` | Định nghĩa Business Rule cho identity và Customer Profile. | Cao Đặng Quốc Vương | P0 | `S1-C360-01`, `S1-C360-02` | Tài liệu Business Rule cho phân giải identity và dựng profile | Tài liệu nêu thứ tự ưu tiên đối sánh cho `customer_id`, email đã chuẩn hóa và phone đã chuẩn hóa; quy định cách hợp nhất hoặc cách ly bản ghi trùng; quy định cách xử lý hoặc báo cáo name, email, phone, gender hoặc birthday bị xung đột; các rule có thể giải thích và kiểm thử bằng ví dụ trùng/xung đột. | BACKLOG |
| `S1-C360-04` | Review contract của Customer Model và Feature Dataset. | Cao Đặng Quốc Vương | P0 | `S1-C360-02`, `S1-ANL-02` | Contract Customer Model và Feature Dataset đã review | Biên bản review ghi nhận phê duyệt hoặc các phát hiện cần xử lý; các field profile bắt buộc và tên/công thức feature nhất quán giữa model, dataset và tài liệu; không còn điểm mơ hồ nghiêm trọng chưa được giải quyết trước khi sinh dữ liệu. | BACKLOG |

**Người review:** Nguyễn Tuấn Minh review ngữ nghĩa của metrics và feature; Nguyễn Khánh Toàn review ánh xạ field nguồn và khả năng triển khai.

### Analytics

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S1-ANL-01` | Định nghĩa booking count, total revenue, first/last booking date và favorite hotel. | Nguyễn Tuấn Minh | P0 | `S1-C360-01` | Định nghĩa KPI và Business Metrics | Mỗi metric có công thức chính xác, field nguồn, đơn vị, cách xử lý date/time và null; nêu rõ booking đã hủy có ảnh hưởng đến booking count và revenue hay không; cách phân xử khi favorite hotel hòa được xác định tất định và ghi chép, bao gồm phương án dự phòng khi không chọn được hotel. | BACKLOG |
| `S1-ANL-02` | Đặc tả Customer Feature Dataset và các công thức. | Nguyễn Tuấn Minh | P0 | `S1-C360-02`, `S1-ANL-01` | Contract Customer Feature Dataset và bảng công thức | Đặc tả tối thiểu gồm `customer_id`, `booking_count`, `total_revenue`, `avg_spending`, `days_since_last_booking` và `favorite_location`; mỗi feature có công thức, nguồn, kiểu dữ liệu, cách xử lý null/default và as-of date; cách xử lý booking đã hủy và rule phân xử favorite hotel phải khớp `S1-ANL-01`. | BACKLOG |
| `S1-ANL-03` | Kiểm tra metrics bằng các ví dụ customer đại diện. | Nguyễn Tuấn Minh | P0 | `S1-ANL-01`, `S1-ANL-02`, `S1-DATA-04` | Bằng chứng kiểm tra metric và nhật ký chênh lệch | Tính giá trị kỳ vọng và giá trị sinh ra cho các customer đại diện, bao phủ trường hợp không có booking, một booking, nhiều booking, booking đã hủy và favorite hotel hòa; mọi khác biệt được giải thích và xử lý hoặc chấp thuận rõ ràng trước khi review. | BACKLOG |

**Người review:** Cao Đặng Quốc Vương review ý nghĩa nghiệp vụ; Nguyễn Khánh Toàn review khả năng tái lập dựa trên dữ liệu đã sinh.

### Kỹ thuật dữ liệu

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S1-DATA-01` | Xây dựng tích hợp API của Team A cho dữ liệu Customer, Booking và Hotel. | Nguyễn Khánh Toàn | P0 | `S1-C360-01` | Quy trình nạp API có thể tái lập và snapshot/manifest đầu vào thô | Chỉ truy xuất dữ liệu Customer, Booking và Hotel qua các API đã được tài liệu hóa; ghi lại endpoint/version, thời điểm truy xuất và manifest đầu vào; xử lý phân trang hoặc cơ chế tương đương để truy xuất đầy đủ; chạy lại với cùng đầu vào tạo ra cùng raw dataset và không truy cập trực tiếp database của Team A. | BACKLOG |
| `S1-DATA-02` | Làm sạch và chuẩn hóa email, phone, giá trị null và bản ghi customer trùng. | Nguyễn Khánh Toàn | P0 | `S1-DATA-01`, `S1-C360-03` | Customer Dataset sạch và các rule chuyển đổi | Áp dụng cách chuẩn hóa email và phone đã được tài liệu hóa; giữ nguyên giá trị gốc khi cần khả năng kiểm toán; phân loại null; áp dụng các rule trùng/xung đột đã được phê duyệt; xuất số lượng và ví dụ cụ thể cho email không hợp lệ, thay đổi do chuẩn hóa phone, giá trị null và bản ghi customer trùng/xung đột. | BACKLOG |
| `S1-DATA-03` | Kiểm tra booking bị thiếu và tính nhất quán tham chiếu. | Nguyễn Khánh Toàn | P0 | `S1-DATA-01`, `S1-DATA-02` | Kết quả kiểm tra và các bản ghi lỗi/bị cách ly | Báo cáo booking có tham chiếu customer hoặc hotel bị thiếu/không xác định, customer mồ côi, ngày sai định dạng và các lỗi quan hệ khác; mỗi nhóm vấn đề đều có số lượng và ví dụ; các dòng không hợp lệ bị loại hoặc cách ly mà không âm thầm thay đổi dữ kiện nguồn. | BACKLOG |
| `S1-DATA-04` | Sinh Customer Dataset và Customer Feature Dataset. | Nguyễn Khánh Toàn | P0 | `S1-C360-04`, `S1-ANL-02`, `S1-DATA-02`, `S1-DATA-03` | Customer Dataset và Customer Feature Dataset có thể tái lập | Tạo Customer Dataset với một dòng canonical profile/identity cho mỗi customer được chấp nhận và Customer Feature Dataset gồm metrics/features dẫn xuất cho Sprint 2; giữ nguyên `customer_id`; bao gồm các cột/công thức profile và feature bắt buộc; có thể chạy lại quy trình sinh từ đầu vào đã khai báo; ghi lại số dòng, dòng bị loại và checksum đầu ra hoặc bằng chứng tương đương. | BACKLOG |
| `S1-DATA-05` | Phát hành Data Quality Report. | Nguyễn Khánh Toàn | P0 | `S1-DATA-02`, `S1-DATA-03`, `S1-DATA-04` | Data Quality Report | Đối với từng nhóm vấn đề phát sinh từ hoạt động làm sạch, kiểm tra và Data Quality Checklist, báo cáo tổng đầu vào, số dòng bị ảnh hưởng, ví dụ cụ thể, cách xử lý và giới hạn đã biết: tính hợp lệ của email, chuẩn hóa phone, bản ghi customer trùng/xung đột, giá trị null theo field, booking bị thiếu, customer mồ côi, ngày sai định dạng, lỗi tham chiếu Customer-to-Booking-to-Hotel, dòng bị loại và dòng bị cách ly. Báo cáo cũng xác nhận tính nhất quán tham chiếu, bằng chứng sinh dataset và việc mỗi vấn đề đã được sửa, hợp nhất, loại bỏ, cách ly hay chấp nhận kèm lý do. | BACKLOG |

**Người review:** Cao Đặng Quốc Vương review mức độ tuân thủ các rule về identity và nghiệp vụ; Nguyễn Tuấn Minh review đầu ra metric và feature.

### Tích hợp và tài liệu

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S1-INT-01` | Tích hợp và kiểm tra luồng đầu-cuối từ API đến Customer 360. | Cao Đặng Quốc Vương | P0 | `S1-DATA-04`, `S1-DATA-05`, `S1-DOC-01` | Bằng chứng tích hợp đầu-cuối và bộ tài liệu demo Sprint Review | Một lần chạy kiểm thử lấy dữ liệu Team A qua API, tạo Customer Profile thống nhất, tính metrics, xuất Feature Dataset và liên kết các phát hiện chất lượng với Data Quality Report; lần chạy có thể lặp lại và mọi lỗi contract hoặc rule đều được ghi nhận, xử lý trước Sprint Review. | BACKLOG |
| `S1-DOC-01` | Viết Customer Dictionary và Business Definition. | Cao Đặng Quốc Vương | P0 | `S1-C360-03`, `S1-ANL-02`, `S1-DATA-04` | Customer Dictionary và Business Definition | Định nghĩa mọi field của Customer Profile, metric và feature với ý nghĩa nghiệp vụ, nguồn, kiểu dữ liệu, công thức, đơn vị, cách xử lý null và ví dụ; phân biệt dòng canonical profile/identity trong Customer Dataset với metrics/features dẫn xuất trong Customer Feature Dataset; ghi chép cách xử lý trùng/xung đột, booking đã hủy và trường hợp favorite hotel hòa; người đọc mới có thể hiểu cách đọc và diễn giải cả hai dataset. | BACKLOG |
| `S1-DOC-02` | Viết README bàn giao cho Sprint 2. | Cao Đặng Quốc Vương | P1 | `S1-DATA-05`, `S1-DOC-01` | README bàn giao cho Sprint 2 | Mô tả đầu vào, ranh giới chỉ nạp qua API, schema đầu ra, các bước làm mới/tái lập, giới hạn chất lượng dữ liệu, Business Rule và công việc tiếp nối đã biết; liên kết Customer Profile, Customer Dataset, Feature Dataset và Data Quality Report; Sprint 2 có thể xác định đầu vào sử dụng được mà không cần giải thích bằng lời. | BACKLOG |

**Người review:** Nguyễn Khánh Toàn review khả năng tái lập và hướng dẫn vận hành; Nguyễn Tuấn Minh review `S1-DOC-01`; Nguyễn Tuấn Minh review `S1-DOC-02`.

## Danh sách kiểm tra Data Quality

- [ ] Tính hợp lệ của email được kiểm tra; các giá trị không hợp lệ được đếm, nêu ví dụ và chỉ định cách xử lý.
- [ ] Giá trị phone được chuẩn hóa nhất quán; các thay đổi và giá trị không thể xử lý được đếm và nêu ví dụ.
- [ ] Bản ghi Customer trùng được phát hiện bằng các rule identity đã ghi chép; trường hợp hợp nhất và cách ly được đếm và nêu ví dụ.
- [ ] Giá trị null được lập hồ sơ theo field; phân biệt rõ field bắt buộc bị thiếu và null tùy chọn được chấp nhận.
- [ ] Tham chiếu Booking bị thiếu hoặc mồ côi được xác định; booking và customer bị ảnh hưởng được đếm và nêu ví dụ.
- [ ] Tính nhất quán tham chiếu Customer-to-Booking-to-Hotel được xác nhận.
- [ ] Cách xử lý booking đã hủy được kiểm tra theo định nghĩa metric đã phê duyệt.
- [ ] Số dòng đã sinh, dòng bị loại/cách ly và bằng chứng khả năng tái lập được ghi lại.
- [ ] Có thể truy vết mọi nhóm vấn đề chất lượng đến Data Quality Report.

## Định nghĩa Hoàn thành Sprint

Sprint 1 chỉ được đánh dấu `DONE` khi đáp ứng tất cả điều kiện sau:

- Customer 360 Model và Customer Profile thống nhất được tạo với `customer_id`, name, email, phone, gender và birthday.
- Customer Metrics và Customer Feature Dataset được sinh với các công thức có tài liệu và có thể giải thích.
- Customer Dataset (các dòng canonical profile/identity) và Customer Feature Dataset (metrics/features dẫn xuất để Sprint 2 sử dụng) được tạo từ các API của Team A theo cách có thể tái lập, không truy cập trực tiếp database.
- Customer Dictionary và Business Definition, README Sprint 2 và Data Quality Report được lưu trong workspace.
- Danh sách kiểm tra Data Quality đạt, bao gồm số lượng và ví dụ cho mọi nhóm vấn đề.
- Các trường hợp identity trùng/xung đột, booking đã hủy và favorite hotel hòa có quyết định được ghi chép cùng bằng chứng kiểm tra.
- Tất cả tiêu chí nghiệm thu P0/P1 và kiểm tra tích hợp đều đạt; không âm thầm miễn trừ phát hiện chưa xử lý.
- Pull Request được review và merge vào `develop`.

## Demo Sprint Review

Sử dụng dữ liệu đại diện, không nhạy cảm và giới hạn demo trong khoảng 30 phút:

1. **Truy xuất dữ liệu API:** Gọi các Customer, Booking và Hotel API của Team A, trình bày manifest đầu vào và chứng minh không truy cập database của Team A.
2. **Customer Profile:** Chọn một customer và trình bày `customer_id`, name, email, phone, gender, birthday cùng kết quả xử lý trùng/xung đột.
3. **Feature Dataset:** Trình bày dòng canonical profile trong Customer Dataset cạnh metrics/features dẫn xuất tương ứng trong Customer Feature Dataset: booking count, revenue, first/last booking date, average spending, days since last booking và favorite hotel/location, bao gồm một ví dụ booking đã hủy.
4. **Giải thích Data Quality và Business Rule:** Trình bày các phát hiện về customer trùng, email thiếu, phone thiếu và booking thiếu, sau đó giải thích cách tính Revenue và Favorite Hotel.

## Thử thách bonus đã hoãn

Các hạng mục này là tùy chọn và không được làm chậm công việc P0. Mỗi hạng mục có trạng thái khởi tạo là `P2 / DEFERRED` và chỉ có thể triển khai sau khi đạt Sprint DoD.

| ID | Bonus | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S1-ANL-04` | Thêm các feature Recency, Frequency, Monetary (RFM). | Nguyễn Tuấn Minh | P2 | Sprint 1 DoD | Đặc tả feature RFM thử nghiệm và đầu ra mẫu | Các công thức, as-of date, cách xử lý booking đã hủy và phép tính mẫu được ghi chép; được đánh dấu rõ là thử nghiệm và không thay đổi contract Feature Dataset bắt buộc khi chưa được phê duyệt. | DEFERRED |
| `S1-ANL-05` | Xây dựng Customer Score thử nghiệm như Gold, Silver và Bronze. | Nguyễn Tuấn Minh | P2 | `S1-ANL-04`, Sprint 1 DoD | Định nghĩa Customer Score thử nghiệm và đầu ra mẫu | Các ngưỡng được ghi chép, có thể giải thích và được kiểm tra bằng ví dụ đại diện; được nêu rõ là ngoài phạm vi bắt buộc của Sprint 1, không được giới thiệu là model production và chỉ dùng làm bối cảnh segmentation trong tương lai. | DEFERRED |
| `S1-DATA-06` | Sinh dataset mẫu gồm 10.000 customer để kiểm thử. | Nguyễn Khánh Toàn | P2 | Sprint 1 DoD | Fixture kiểm thử tổng hợp gồm 10.000 customer, có seed | Quy trình sinh có thể tái lập từ seed đã khai báo; dữ liệu tổng hợp được ghi nhãn không dùng cho production; các trường hợp biên về profile, booking, hotel và chất lượng được thể hiện mà không làm lộ dữ liệu customer thật. | DEFERRED |
| `S1-DOC-03` | Thiết kế Semantic Layer ánh xạ Business Metric sang SQL Definition và API. | Cao Đặng Quốc Vương | P2 | `S1-DOC-01`, Sprint 1 DoD | Tài liệu khái niệm và ánh xạ Semantic Layer | Ánh xạ các metric đã thống nhất sang định nghĩa nghiệp vụ, định nghĩa logic/SQL và biểu diễn API; xác định trách nhiệm sở hữu và các quyết định contract chưa giải quyết; chỉ là đề xuất thiết kế trừ khi được phê duyệt riêng. | DEFERRED |
