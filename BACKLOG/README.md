# Backlog Customer Intelligence Platform

## Bối cảnh và mục tiêu

Backlog này là điểm bắt đầu để Team B triển khai Customer Intelligence Platform v1.0 trong sáu tuần. Team B chịu trách nhiệm chuyển dữ liệu Customer, Booking và Hotel do Team A cung cấp qua API thành Customer Profile, insight, recommendation có thể giải thích và Customer Intelligence API để Team C tích hợp.

```text
Sprint 1: Customer 360 Foundation
    -> Sprint 2: Customer Segmentation & Insight Engine
    -> Sprint 3: Recommendation & Customer Intelligence API
```

Mỗi Sprint kéo dài hai tuần.

| Sprint | Thời lượng | Mục tiêu | Đầu ra chính |
|---|---|---|---|
| Sprint 1 - Customer 360 Foundation | 2 tuần | Xây nền tảng Customer 360 từ dữ liệu Team A | Customer Profile, Customer Metrics, Customer Feature Dataset, Data Quality Report |
| Sprint 2 - Customer Segmentation & Insight Engine | 2 tuần | Chuyển dữ liệu đã chuẩn hóa thành business insight | Customer Segmentation, Customer Score, Customer Insight API, Dashboard |
| Sprint 3 - Recommendation & Customer Intelligence API | 2 tuần | Hoàn thiện Customer Intelligence Platform v1.0 thành dịch vụ dùng lại được | Rule-based Recommendation, Business Rule Engine, Customer Intelligence API, tài liệu tích hợp Team C |

## Phân công và phạm vi trách nhiệm

| Người phụ trách | Vai trò | Phạm vi chính |
|---|---|---|
| Cao Đặng Quốc Vương | Customer Intelligence Lead | Customer 360, Business Rule, Segmentation, Rule Engine, Recommendation Strategy, review kiến trúc và phối hợp với Team C |
| Nguyễn Tuấn Minh | Analytics & API Engineer | Customer Metrics, KPI, Dashboard, Insight API, Swagger và tài liệu API |
| Nguyễn Khánh Toàn | Data Engineer | API Integration, Data Cleaning, Data Validation, Feature Dataset, Scoring Pipeline và Recommendation Pipeline |

Mỗi task có đúng một người phụ trách chịu trách nhiệm chính. Người review và người phối hợp, nếu có, phải được ghi riêng và không thay thế trách nhiệm của người phụ trách.

## Luồng kiến trúc

```text
Team A APIs
    -> Customer Profile/Feature Dataset
    -> Segment/Score
    -> Recommendation
    -> Customer Intelligence API
    -> Team C
```

- Team B chỉ lấy dữ liệu Customer, Booking và Hotel của Team A qua API; không được truy cập trực tiếp database của Team A.
- Business Rule phải được tài liệu hóa và giải thích được, không chỉ tồn tại trong source code.
- Rule của Sprint 3 phải được đọc từ YAML hoặc JSON và thay đổi được mà không sửa source code.
- Recommendation phải nêu được segment, score, feature hoặc rule làm căn cứ.
- Contract với Team A và Team C phải được kiểm thử tích hợp.
- Sprint 3 chỉ hoàn thành khi Team C gọi Customer Intelligence API thành công.

## Quy ước Backlog

### Task ID

Task ID có dạng `S<sprint>-<C360|ANL|DATA|INT|DOC>-<nn>`, ví dụ `S2-ANL-03`.

| Mã | Nhóm công việc |
|---|---|
| `C360` | Customer 360, Segmentation, Business Rule và Recommendation Strategy |
| `ANL` | Analytics, KPI, Dashboard và API |
| `DATA` | Data Integration, Pipeline, Dataset và Validation |
| `INT` | Tích hợp liên team hoặc tích hợp đầu-cuối |
| `DOC` | Tài liệu, demo và phát hành |

### Mức độ ưu tiên

| Mức độ ưu tiên | Ý nghĩa |
|---|---|
| `P0` | Bắt buộc để đạt mục tiêu Sprint |
| `P1` | Quan trọng nhưng không chặn mục tiêu cốt lõi của Sprint |
| `P2` | Bonus hoặc hướng mở rộng; chỉ bắt đầu sau khi các task `P0` hoàn thành và không được làm chậm `P0` |

### Trạng thái

| Trạng thái | Ý nghĩa |
|---|---|
| `BACKLOG` | Chưa đủ điều kiện bắt đầu |
| `TODO` | Đã đủ đầu vào và có thể bắt đầu |
| `IN PROGRESS` | Đang thực hiện |
| `BLOCKED` | Có blocker được ghi rõ |
| `REVIEW` | Chờ review hoặc nghiệm thu |
| `DONE` | Đạt tiêu chí nghiệm thu và Định nghĩa Hoàn thành |
| `DEFERRED` | Hoãn khỏi Sprint hiện tại |

### Phụ thuộc

- Phụ thuộc ghi task ID hoặc đầu vào bên ngoài phải hoàn thành trước khi task bắt đầu.
- `None` nghĩa là task không có phụ thuộc bắt buộc.
- Task có phụ thuộc chưa hoàn thành giữ trạng thái `BACKLOG`; task chỉ chuyển sang `TODO` khi mọi phụ thuộc bắt buộc đã hoàn thành hoặc có dữ liệu thay thế được chấp thuận.
- Khi phụ thuộc bị chặn, người phụ trách chuyển task sang `BLOCKED`, ghi rõ trở ngại, người hoặc team cần xử lý và điều kiện gỡ trở ngại.

## Thỏa thuận làm việc

- Mỗi task phải có đúng một người phụ trách, mức độ ưu tiên, phụ thuộc, sản phẩm bàn giao và tiêu chí nghiệm thu có thể kiểm tra.
- Người phụ trách cập nhật trạng thái và trở ngại ngay khi trạng thái công việc thay đổi.
- Người review được ghi riêng; người phụ trách không tự xác nhận phần review bắt buộc của chính mình.
- Thay đổi API, schema hoặc Business Rule phải cập nhật tài liệu liên quan và thông báo cho bên phụ thuộc.
- File Sprint là nguồn chuẩn cho mô tả task và tiêu chí nghiệm thu chi tiết; Product Backlog chỉ là chỉ mục theo dõi xuyên Sprint.
- Bonus Challenge luôn dùng `P2`, khởi tạo ở `DEFERRED` và không được làm chậm công việc `P0`.

## Định nghĩa Sẵn sàng

Một task có thể chuyển sang `TODO` khi:

- Mô tả đầu ra, sản phẩm bàn giao và tiêu chí nghiệm thu đã rõ.
- Đã chỉ định đúng một người phụ trách.
- Phụ thuộc bắt buộc đã hoàn thành hoặc có dữ liệu thay thế được chấp thuận.
- API, schema hoặc Business Rule liên quan có phiên bản hay tài liệu tham chiếu.

## Định nghĩa Hoàn thành

Một task hoặc Epic chỉ được đánh dấu `DONE` khi:

- Sản phẩm bàn giao đã được tạo và lưu trong workspace.
- Tiêu chí nghiệm thu đã được kiểm tra và có bằng chứng phù hợp.
- Business Rule liên quan đã được tài liệu hóa và giải thích được.
- Kiểm tra Data Quality hoặc Product Quality liên quan đã đạt.
- Pull Request đã được review và merge vào `develop`.
- README hoặc tài liệu sử dụng đã được cập nhật khi contract thay đổi.

Ngoài các điều kiện chung, Sprint 3 chỉ được đánh dấu hoàn thành sau khi Team C gọi Customer Intelligence API thành công và nhận được kết quả hợp lệ.

## Điều hướng Backlog

Các tài liệu Sprint là nguồn chính thức; Backlog Markdown chuyển mục tiêu và Epic thành task có thể theo dõi và nghiệm thu.

| Tài liệu | Nội dung phụ trách | Tài liệu Sprint nguồn |
|---|---|---|
| [Sprint 1 - Customer 360 Foundation](SPRINT_1_CUSTOMER_360_FOUNDATION.md) | Mục tiêu, task, kiểm tra chất lượng, Định nghĩa Hoàn thành và demo Sprint 1 | [Team B Customer Intelligent Platform - Sprint 1](../docs/Team_B_Customer_Intelligent_Platform_Sprint_1.docx) |
| [Sprint 2 - Customer Segmentation & Insight Engine](SPRINT_2_SEGMENTATION_INSIGHT.md) | Mục tiêu, task, kiểm tra xác nhận, Định nghĩa Hoàn thành và demo Sprint 2 | [Team B Customer Intelligent Platform - Sprint 2](../docs/Team_B_Customer_Intelligent_Platform_Sprint_2.docx) |
| [Sprint 3 - Recommendation & Customer Intelligence API](SPRINT_3_RECOMMENDATION_API.md) | Mục tiêu, task, kiểm tra chất lượng sản phẩm, phát hành, Định nghĩa Hoàn thành và demo Sprint 3 | [Team B Customer Intelligent Platform - Sprint 3](../docs/Team_B_Customer_Intelligent_Platform_Sprint_3.docx) |
| [Product Backlog](PRODUCT_BACKLOG.md) | Chỉ mục task xuyên ba Sprint, không lặp tiêu chí nghiệm thu chi tiết | Tổng hợp từ ba Sprint Backlog |
