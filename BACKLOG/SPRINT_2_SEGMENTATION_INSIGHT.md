# Sprint 2: Customer Segmentation & Insight Engine

**Tài liệu Sprint nguồn:** [Team B Customer Intelligent Platform - Sprint 2](../docs/Team_B_Customer_Intelligent_Platform_Sprint_2.docx)

## Khung Sprint

- **Thời lượng:** 2 tuần
- **Trưởng nhóm chịu trách nhiệm:** Cao Đặng Quốc Vương, Customer Intelligence Lead
- **Mục tiêu Sprint:** Chuyển Customer Profile và Customer Feature Dataset đã chuẩn hóa từ Sprint 1 thành Customer Segmentation và Customer Score có thể giải thích; cung cấp Customer Insight API cùng Dashboard đơn giản cho Marketing, CRM và các team sử dụng dữ liệu đầu ra.
- **Kết quả cần đạt:** Mỗi customer hợp lệ thuộc đúng một trong sáu segment, có bộ điểm Recency, Frequency, Monetary và customer score RFM-only theo scope-change đã duyệt; `engagement_score` được ghi rõ là deferred/null cho tới khi có input và scope-change mới; kết quả truy vấn được qua API, đối chiếu được trên Dashboard và có tài liệu giải thích rule, công thức cùng chất lượng dữ liệu.
- **Quy ước trạng thái:** Task bắt buộc bắt đầu ở `BACKLOG`; chỉ chuyển sang `TODO` khi phụ thuộc và đầu vào đã sẵn sàng.

### Bối cảnh và quyết định kinh doanh

Sprint 2 biến nền tảng dữ liệu của Sprint 1 thành insight phục vụ trực tiếp cho hoạt động kinh doanh. Segment, score, API và Dashboard phải hỗ trợ rõ bốn quyết định sau:

- **Voucher targeting:** Chọn đúng nhóm khách hàng cho ưu đãi thay vì gửi đại trà.
- **Upsell:** Xác định khách hàng có giá trị hoặc tiềm năng để đề xuất sản phẩm, dịch vụ phù hợp.
- **Churn risk:** Phát hiện khách hàng có dấu hiệu rời bỏ để ưu tiên hoạt động giữ chân.
- **VIP identification:** Nhận diện khách hàng VIP nhất quán để áp dụng chính sách chăm sóc tương ứng.

### Phạm vi

- Thiết kế và triển khai rule-based segmentation cho đúng sáu segment: VIP, High Value, Potential, New Customer, Inactive và Churn Risk.
- Bảo đảm mỗi customer hợp lệ thuộc đúng một segment theo precedence tất định và fallback đã phê duyệt.
- Tính Recency, Frequency, Monetary và customer score RFM-only theo công thức có thể tái lập; Engagement chỉ active sau scope-change riêng.
- Sinh Customer Score Dataset và báo cáo validation trước khi phát hành dữ liệu.
- Cung cấp Customer Insight API cho profile, segment, score và danh sách segment.
- Xây Dashboard đơn giản gồm Segment Distribution, Revenue Distribution và VIP List; ưu tiên tính đúng và khả năng làm mới dữ liệu, không đặt mục tiêu thiết kế giao diện phức tạp.
- Viết Rule Definition, Score Formula, API Usage và Dashboard Guide để bàn giao cho Sprint 3.

### Ngoài phạm vi

- Đưa K-Means, clustering hoặc mô hình Machine Learning vào vận hành thực tế; thử nghiệm K-Means chỉ là Bonus Challenge tùy chọn.
- Hệ thống gợi ý nâng cao hoặc Recommendation Engine; đây là phạm vi của Sprint sau, không phải sản phẩm bàn giao của Sprint 2.
- Dashboard đạt chuẩn vận hành thực tế với phân quyền phức tạp, giám sát vận hành, khả năng mở rộng lớn hoặc cập nhật theo thời gian thực; Sprint 2 chỉ yêu cầu Dashboard đơn giản, làm mới được từ dữ liệu hiện hành.
- Biến các Bonus Challenge thành điều kiện hoàn thành Sprint; persona, CLV đơn giản và Business Rule Engine có thể cấu hình vẫn là hạng mục tùy chọn `P2 / DEFERRED`.

## Kiến trúc mục tiêu

```text
Sprint 1 Customer Profile + Customer Feature Dataset
    -> Data Validation
    -> Rule-based Segmentation + RFM/Engagement Scoring
    -> Customer Score Dataset
    -> Customer Insight API + Dashboard đơn giản
    -> Sprint 3 Recommendation & Customer Intelligence API
```

Customer Profile và Customer Feature Dataset là nguồn đầu vào chuẩn. Segmentation và scoring phải dùng cùng snapshot và as-of date; Customer Score Dataset là nguồn đối chiếu cho API và Dashboard. Business Rule và công thức phải được tài liệu hóa, quản lý phiên bản và giải thích được, không được chỉ tồn tại trong source code.

## Đầu vào bắt buộc từ Sprint 1

| Đầu vào | Nguồn | Mục đích sử dụng bắt buộc |
|---|---|---|
| Customer Profile | Sprint 1 | Identity và thuộc tính profile để cung cấp qua API, phân tích và truy vết customer |
| Customer Feature Dataset | Sprint 1 | Các feature nguồn cho segmentation, Recency, Frequency, Monetary và Engagement |
| Business Metrics và Business Definition | Sprint 1 | Công thức revenue, booking count, last booking date cùng ý nghĩa field |
| Data Quality Report | Sprint 1 | Giới hạn dữ liệu, dòng bị loại/cách ly và vấn đề chất lượng cần kiểm soát trước scoring |
| README bàn giao Sprint 2 | `S1-DOC-02` | Schema, cách làm mới dữ liệu, Business Rule và hướng dẫn tái lập đầu vào |

## Backlog task

Mỗi task có đúng một người phụ trách chịu trách nhiệm chính. Người review được liệt kê riêng và không thay thế người phụ trách. Tiêu chí nghiệm thu là các kiểm tra có thể quan sát hoặc tái lập.

### Customer Segmentation

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S2-C360-01` | Định nghĩa Segmentation Framework và precedence. | Cao Đặng Quốc Vương | P0 | Customer Profile, Customer Feature Dataset, Business Metrics và Data Quality Report của Sprint 1 | Segmentation Framework và ma trận precedence/fallback đã phê duyệt | Framework xác định tập đầu vào, as-of date và đúng sáu giá trị hợp lệ: VIP, High Value, Potential, New Customer, Inactive, Churn Risk; ghi rõ thứ tự precedence khi một customer khớp nhiều rule và một fallback thuộc chính sáu segment khi customer không khớp rule chuyên biệt; cùng một đầu vào luôn trả về đúng một segment, không trả về danh sách, giá trị ngoài tập hoặc null. | DONE |
| `S2-C360-02` | Tài liệu hóa rule cho VIP, High Value, Potential, New Customer, Inactive và Churn Risk. | Cao Đặng Quốc Vương | P0 | `S2-C360-01` | Rule Definition cho sáu segment | Mỗi segment có mục đích kinh doanh, field nguồn, toán tử, threshold đã được xác nhận, as-of date, cách xử lý điều kiện biên và dữ liệu thiếu, cùng ví dụ đạt/không đạt điều kiện; threshold minh họa trong Sprint Book không được coi là quy tắc áp dụng thực tế trước khi phê duyệt; tài liệu nêu rõ rule được ưu tiên theo precedence, thời điểm áp dụng fallback và contract của `secondary_flags`. | DONE |
| `S2-C360-03` | Triển khai và review logic rule-based segmentation. | Cao Đặng Quốc Vương | P0 | `S2-C360-01`, `S2-C360-02`, `S2-DATA-01` | Logic segmentation đã review và bộ kiểm thử rule | Logic áp dụng đúng phiên bản Rule Definition, precedence và fallback trên các dòng vượt qua pre-validation; mỗi customer hợp lệ nhận đúng một segment trong sáu giá trị cho phép và không có segment null; bộ kiểm thử bao phủ từng segment, điều kiện biên, trường hợp nhiều rule cùng khớp, không có rule chuyên biệt phù hợp và feature thiếu; kết quả ghi rõ rule/threshold đã áp dụng để có thể giải thích. | BACKLOG |
| `S2-C360-04` | Kiểm tra khả năng giải thích segment bằng các kịch bản kinh doanh. | Cao Đặng Quốc Vương | P0 | `S2-C360-03`, `S2-DATA-03` | Bộ kịch bản kiểm tra và nhật ký kết quả segmentation | Có ít nhất một kịch bản đại diện cho từng segment, cùng kịch bản kiểm tra xung đột precedence và fallback; với mỗi customer, kết quả nêu giá trị feature, rule phù hợp, threshold và precedence hoặc fallback quyết định segment, đồng thời chỉ ra quyết định kinh doanh được hỗ trợ; mọi sai lệch được xử lý hoặc chấp thuận có lý do trước Sprint Review. | BACKLOG |

**Người review:** Nguyễn Tuấn Minh review tính hữu ích đối với voucher targeting, upsell, churn risk và VIP identification; Nguyễn Khánh Toàn review khả năng triển khai và tính nhất quán của input field.

### Scoring Pipeline và Data Validation

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S2-DATA-01` | Thực hiện pre-validation cho revenue, booking trùng và feature thiếu. | Nguyễn Khánh Toàn | P0 | Customer Feature Dataset, Business Metrics và Data Quality Report của Sprint 1; `S2-C360-01` | Kết quả pre-validation và danh sách dòng đủ điều kiện xử lý | Trước segmentation và scoring, kiểm tra và đếm đầy đủ revenue âm hoặc không hợp lệ, booking trùng và feature bắt buộc bị thiếu; mỗi nhóm lỗi có `customer_id` hoặc row identifier, ví dụ và lý do; xác định rõ các dòng đủ điều kiện đi tiếp, đồng thời chuyển danh sách lỗi cho `S2-DATA-03` để từ chối hoặc cách ly; không tự sửa hoặc bỏ qua lỗi. | BACKLOG |
| `S2-DATA-02` | Xây dựng scoring pipeline RFM-only cho Recency, Frequency và Monetary. | Nguyễn Khánh Toàn | P0 | `S2-DATA-01`, `S2-DOC-03` | Scoring pipeline có thể tái lập | Pipeline ghi rõ input field, as-of date, công thức RFM-only, thang điểm, trọng số `R=F=M=1`, `formula_version = sprint2-score-rfm-v1`, cách xử lý null và booking không hợp lệ; output có `engagement_score = null`, `score_basis = "RFM_ONLY"` và `active_components = ["R", "F", "M"]`; cùng input snapshot và cấu hình luôn tạo ra cùng kết quả; pipeline chỉ tính điểm cho các dòng vượt qua pre-validation và giữ lại lý do đối với các dòng không đủ điều kiện. Engagement không được tự tạo proxy trong task này. | BACKLOG |
| `S2-DATA-03` | Sinh và kiểm tra Customer Score Dataset. | Nguyễn Khánh Toàn | P0 | `S2-C360-03`, `S2-DATA-02` | Customer Score Dataset đã kiểm tra và tập dòng cách ly | Mỗi customer hợp lệ có đúng một dòng gồm tối thiểu `run_id`, `customer_id`, `segment`, `rule_id`, `rule_version`, `secondary_flags`, `explanation`, `as_of_date`, `data_version`, `recency_score`, `frequency_score`, `monetary_score`, `engagement_score`, `customer_score`, `score_basis`, `active_components` và `formula_version`; trong scope RFM-only, `engagement_score` phải là `null` và `score_basis` phải là `RFM_ONLY`; sau khi segmentation và scoring hoàn tất, kiểm tra segment null, segment ngoài sáu giá trị cho phép, score thiếu hoặc ngoài phạm vi và bản ghi đầu ra trùng; dòng đầu vào không đủ điều kiện hoặc đầu ra không hợp lệ được từ chối/cách ly kèm lý do; số dòng đầu vào, hợp lệ, bị từ chối và cách ly được đối soát; chạy lại từ cùng snapshot/cấu hình cho cùng kết quả và có checksum hoặc bằng chứng tương đương. | BACKLOG |
| `S2-DATA-04` | Phát hành báo cáo validation Sprint 2. | Nguyễn Khánh Toàn | P0 | `S2-DATA-01`, `S2-DATA-03`, `S2-ANL-04` | Sprint 2 Validation Report | Báo cáo tổng hợp số lượng và ví dụ cho revenue âm, booking trùng, feature thiếu, segment null, score hoặc segment không hợp lệ và dòng bị từ chối/cách ly; xác nhận phân bố sáu segment, phạm vi của từng score, khả năng tái lập và kết quả đối soát dataset/API/Dashboard; mọi lỗi còn mở có người phụ trách, mức ảnh hưởng và quyết định xử lý rõ ràng. | BACKLOG |

**Người review:** Cao Đặng Quốc Vương review việc tuân thủ Segmentation Framework và Business Rule; Nguyễn Tuấn Minh review công thức score và kết quả đối soát KPI.

### Insight API, Analytics và Dashboard

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S2-ANL-01` | Đặc tả API contract cho profile, segment, score và danh sách segment. | Nguyễn Tuấn Minh | P0 | Customer Profile; `S2-C360-01`, `S2-DOC-03` | Customer Insight API specification | Đặc tả `GET /customer/{id}/profile`, `GET /customer/{id}/segment`, `GET /customer/{id}/score` và `GET /segments`; với mỗi endpoint, ghi rõ tham số đường dẫn, các field và kiểu dữ liệu trong nội dung phản hồi, mã trạng thái, lỗi khi không tìm thấy customer và ví dụ; phản hồi segment có `customer_id`, `segment`, `secondary_flags`, phiên bản rule và explanation; phản hồi score có R/F/M, `engagement_score = null`, `score_basis = "RFM_ONLY"`, tổng điểm, as-of date và `formula_version = "sprint2-score-rfm-v1"` trong scope hiện tại; `GET /segments` chỉ trả về sáu segment chính thức cùng metadata cần thiết. | BACKLOG |
| `S2-ANL-02` | Triển khai Customer Insight API. | Nguyễn Tuấn Minh | P0 | `S2-ANL-01`, `S2-DATA-03` | Customer Insight API chạy được | Bốn endpoint tuân thủ contract và đọc dữ liệu từ Customer Profile/Customer Score Dataset hiện hành; yêu cầu hợp lệ nhận phản hồi thành công với đầy đủ field, còn ID không tồn tại nhận mã trạng thái và nội dung lỗi đã đặc tả; segment không null và thuộc sáu giá trị cho phép; score khớp chính xác với dòng tương ứng trong dataset; lỗi không làm lộ dữ liệu và không trả dữ liệu cũ dưới dạng phản hồi thành công. | BACKLOG |
| `S2-ANL-03` | Xây Dashboard gồm Segment Distribution, Revenue Distribution và VIP List. | Nguyễn Tuấn Minh | P0 | `S2-DATA-03` | Dashboard đơn giản chạy được | Dashboard hiển thị số lượng và tỷ lệ customer theo đủ sáu segment, Revenue Distribution theo định nghĩa revenue đã phê duyệt và VIP List có `customer_id`, score cùng các field cần thiết; hiển thị as-of date và thời điểm làm mới; sau khi làm mới Customer Score Dataset, thao tác làm mới cập nhật cả ba màn hình mà không cần sửa dữ liệu hoặc source code theo cách thủ công. | BACKLOG |
| `S2-ANL-04` | Đối soát KPI và kết quả API với Customer Score Dataset. | Nguyễn Tuấn Minh | P0 | `S2-ANL-02`, `S2-ANL-03` | Bằng chứng đối soát API, Dashboard và dataset | Với snapshot đã khai báo, kiểm tra customer đại diện của cả sáu segment và chứng minh profile, segment cùng score từ API khớp dataset; tổng customer trên Segment Distribution bằng số dòng hợp lệ, tổng Revenue Distribution khớp dataset trong giới hạn sai số làm tròn đã ghi chép và VIP List chứa đầy đủ các customer thuộc segment VIP; mọi chênh lệch được ghi nhận và xử lý trước khi phát hành. | BACKLOG |

**Người review:** Cao Đặng Quốc Vương review API explanation và ý nghĩa nghiệp vụ của Dashboard; Nguyễn Khánh Toàn review nguồn dữ liệu, cơ chế làm mới và khả năng tái lập kết quả.

### Tích hợp và tài liệu

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S2-INT-01` | Tích hợp luồng Customer Feature Dataset -> Segment/Score -> Insight API/Dashboard. | Cao Đặng Quốc Vương | P0 | `S2-C360-04`, `S2-DATA-04`, `S2-ANL-04`, `S2-DOC-01`, `S2-DOC-02`, `S2-DOC-03` | Bằng chứng tích hợp đầu-cuối, bằng chứng Team C gọi Customer Insight API và bộ dữ liệu demo Sprint Review | Một lần chạy từ Customer Profile và Customer Feature Dataset đã quản lý phiên bản thực hiện validation, tạo segment/score, phát hành Customer Score Dataset, cung cấp dữ liệu cho bốn endpoint và làm mới ba màn hình Dashboard; Team C hoặc một downstream consumer được chỉ định gọi thành công Customer Insight API theo tài liệu, lưu request/response đã khử dữ liệu nhạy cảm cùng thời điểm và snapshot; profile, segment và score của cùng một customer nhất quán giữa dataset, API và Dashboard; dòng lỗi được cách ly và ghi nhận trong Validation Report; lần chạy có thể tái lập theo tài liệu. | BACKLOG |
| `S2-DOC-01` | Viết API Usage và Dashboard Guide. | Nguyễn Tuấn Minh | P1 | `S2-ANL-01`, `S2-ANL-02`, `S2-ANL-03` | API Usage và Dashboard Guide | Hướng dẫn có ví dụ yêu cầu và phản hồi cho cả bốn endpoint, các mã trạng thái và lỗi thường gặp, cùng cách đọc explanation và score; mô tả cách mở, làm mới và diễn giải Segment Distribution, Revenue Distribution, VIP List cùng as-of date; Marketing hoặc team sử dụng dữ liệu có thể tự thực hiện luồng tra cứu cơ bản theo tài liệu. | BACKLOG |
| `S2-DOC-02` | Viết Rule Definition cho Customer Segmentation. | Cao Đặng Quốc Vương | P0 | `S2-C360-02`, `S2-C360-04` | Rule Definition đã review | Tài liệu định nghĩa đủ sáu segment, threshold, field nguồn, điều kiện biên, precedence, fallback, phiên bản rule và ví dụ; giải thích mối liên hệ với bốn quyết định kinh doanh; nội dung khớp logic chạy thực tế và cho phép truy vết từ kết quả segment về rule đã áp dụng. | BACKLOG |
| `S2-DOC-03` | Viết Score Formula RFM-only và ghi nhận Engagement deferred. | Nguyễn Tuấn Minh | P0 | Business Metrics của Sprint 1, `S2-C360-01` | Approved RFM-only Score Formula draft | Tài liệu ghi rõ input field R/F/M, Engagement deferred theo scope-change, as-of date, thang điểm, threshold approved draft, trọng số `R=F=M=1`, công thức RFM-only, range 0–100, `ROUND_HALF_UP`, `formula_version`, `score_basis`, cách xử lý null, booking trùng, revenue âm và dòng bị cách ly; có phép tính mẫu tái lập cho RFM-only. | DONE |

**Người review:** Nguyễn Khánh Toàn review hướng dẫn tái lập và ánh xạ input/output; Cao Đặng Quốc Vương review `S2-DOC-01` và `S2-DOC-03`; Nguyễn Tuấn Minh review tính nhất quán của `S2-DOC-02` với API/Dashboard.

## Danh sách kiểm tra validation

- [ ] Revenue âm hoặc không hợp lệ, booking trùng và feature bắt buộc bị thiếu được phát hiện, đếm và nêu ví dụ trong pre-validation trước segmentation và scoring.
- [ ] Booking trùng được phát hiện theo khóa/rule đã tài liệu hóa; ảnh hưởng đến Frequency và Monetary được kiểm soát.
- [ ] Feature bắt buộc bị thiếu được thống kê theo field; không có dòng lỗi nào được đưa vào scoring mà không được ghi nhận.
- [ ] Mọi customer hợp lệ có đúng một segment trong VIP, High Value, Potential, New Customer, Inactive hoặc Churn Risk.
- [ ] Không có segment null; trường hợp nhiều rule cùng khớp dùng đúng precedence và trường hợp không khớp rule chuyên biệt dùng đúng fallback đã phê duyệt.
- [ ] Recency, Frequency, Monetary, Engagement và customer score nằm trong range đã tài liệu hóa và có thể tái lập.
- [ ] Sau khi segmentation và scoring hoàn tất, segment null, segment hoặc score không hợp lệ và bản ghi đầu ra trùng được phát hiện; dòng lỗi được từ chối hoặc cách ly kèm lý do.
- [ ] Số dòng đầu vào bằng tổng số dòng đầu ra hợp lệ, bị từ chối và bị cách ly theo quy tắc đối soát đã công bố.
- [ ] API, Dashboard và Customer Score Dataset dùng cùng snapshot/as-of date và cho kết quả nhất quán.
- [ ] Segment Distribution, Revenue Distribution và VIP List làm mới được từ dữ liệu hiện hành.
- [ ] Mọi nhóm lỗi và kết quả kiểm tra được truy vết đến Sprint 2 Validation Report.

## Định nghĩa Hoàn thành Sprint

Sprint 2 chỉ được đánh dấu `DONE` khi đáp ứng tất cả điều kiện sau:

- Segmentation Framework, Rule Definition và precedence/fallback đã được phê duyệt; mỗi customer hợp lệ thuộc đúng một trong sáu segment và không có segment null.
- Scoring pipeline tạo Recency, Frequency, Monetary và customer score RFM-only theo công thức có tài liệu, version và khả năng tái lập; `engagement_score = null` và `score_basis = "RFM_ONLY"` cho tới khi có scope-change Engagement riêng.
- Customer Score Dataset được sinh, đối soát số dòng và kiểm tra theo danh sách validation; mọi dòng không hợp lệ được từ chối hoặc cách ly có lý do.
- Các endpoint `GET /customer/{id}/profile`, `GET /customer/{id}/segment`, `GET /customer/{id}/score` và `GET /segments` chạy đúng API contract và khớp dataset.
- Dashboard đơn giản hiển thị Segment Distribution, Revenue Distribution và VIP List, làm mới được từ Customer Score Dataset hiện hành.
- Rule Definition, Score Formula, API Usage, Dashboard Guide và Sprint 2 Validation Report được lưu trong workspace và nhất quán với implementation.
- Luồng Customer Feature Dataset -> Segment/Score -> Insight API/Dashboard chạy đầu-cuối, có bằng chứng và có thể lặp lại.
- Team C hoặc một downstream consumer được chỉ định gọi thành công Customer Insight API và có bằng chứng request/response đã khử dữ liệu nhạy cảm; đây là điều kiện bắt buộc, không được thay bằng kiểm thử nội bộ Team B.
- Tất cả tiêu chí nghiệm thu P0/P1 và kiểm tra tích hợp đều đạt; Pull Request được review và merge vào `develop`.

## Demo Sprint Review

Sử dụng dữ liệu đại diện, không nhạy cảm và giới hạn demo trong khoảng 40 phút:

1. **Từ profile đến segment:** Gọi `GET /customer/1001/profile`, trình bày Customer Profile và các feature nguồn, xác định một trong sáu segment, sau đó giải thích rule, threshold, precedence hoặc fallback đã áp dụng.
2. **Giải thích score:** Chọn một customer, tính lại Recency, Frequency, Monetary, Engagement và customer score từ input field/as-of date, sau đó đối chiếu Customer Score Dataset.
3. **Dashboard:** Làm mới dữ liệu hiện hành và trình bày Segment Distribution, Revenue Distribution cùng VIP List; đối chiếu tổng customer và revenue với dataset.
4. **Insight API:** Gọi `GET /customer/1001/segment` và `GET /customer/1001/score`, trình bày nội dung phản hồi gồm segment, score và explanation, sau đó gọi `GET /segments` và chứng minh kết quả khớp Customer Score Dataset.
5. **Downstream consumer:** Từ Team C hoặc consumer được chỉ định, gọi thành công Customer Insight API; trình bày request/response đã khử dữ liệu nhạy cảm, mã trạng thái, thời điểm và snapshot/as-of date, rồi chứng minh kết quả được consumer tiếp nhận.

## Thử thách bonus đã hoãn

Các hạng mục này là tùy chọn và không được làm chậm công việc P0. Mỗi hạng mục có trạng thái khởi tạo là `P2 / DEFERRED` và chỉ có thể triển khai sau khi đạt Sprint DoD.

| ID | Bonus | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S2-ANL-05` | So sánh K-Means Clustering với rule-based segmentation. | Nguyễn Tuấn Minh | P2 | Sprint 2 DoD | Báo cáo thử nghiệm K-Means và bảng so sánh | Ghi rõ feature, cách chuẩn hóa, số cluster và seed; so sánh phân bố, khả năng giải thích và các trường hợp khác biệt với sáu segment rule-based; không thay thế đặc tả segmentation bắt buộc khi chưa được phê duyệt. | DEFERRED |
| `S2-C360-05` | Xây dựng persona như Luxury Traveler, Family Traveler và Business Traveler. | Cao Đặng Quốc Vương | P2 | Sprint 2 DoD | Bộ persona thử nghiệm và ánh xạ feature | Mỗi persona có mục đích, feature/rule hỗ trợ và ví dụ; nêu rõ persona có thể chồng lấp, trong khi mỗi customer vẫn chỉ thuộc đúng một trong sáu segment chính thức. | DEFERRED |
| `S2-ANL-06` | Tính Customer Lifetime Value (CLV) ở mức đơn giản. | Nguyễn Tuấn Minh | P2 | Sprint 2 DoD | Công thức CLV đơn giản và đầu ra mẫu | Công thức, kỳ quan sát, giả định, đơn vị và input field được ghi chép; có phép tính mẫu tái lập được, nêu rõ giới hạn và không được coi là mô hình dự báo dùng trong thực tế. | DEFERRED |
| `S2-C360-06` | Xây Business Rule Engine có thể cấu hình, đọc rule từ YAML hoặc JSON. | Cao Đặng Quốc Vương | P2 | Sprint 2 DoD, `S2-DOC-02` | Bản thử nghiệm Rule Engine và file cấu hình mẫu | Rule Engine đọc rule, precedence và fallback từ YAML hoặc JSON; thay đổi cấu hình hợp lệ làm thay đổi kết quả mà không cần sửa source code; cấu hình không hợp lệ bị từ chối kèm thông báo rõ ràng; bản thử nghiệm không làm chậm hoặc thay thế logic P0 của Sprint 2. | DEFERRED |
