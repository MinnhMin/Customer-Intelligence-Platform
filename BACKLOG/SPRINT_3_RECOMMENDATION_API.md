# Sprint 3: Recommendation & Customer Intelligence API

**Tài liệu Sprint nguồn:** [Team B Customer Intelligent Platform - Sprint 3](../docs/Team_B_Customer_Intelligent_Platform_Sprint_3.docx)

## Khung Sprint

- **Thời lượng:** 2 tuần
- **Trưởng nhóm chịu trách nhiệm:** Cao Đặng Quốc Vương, Customer Intelligence Lead
- **Mục tiêu Sprint:** Hoàn thiện Customer Intelligence Platform v1.0 thành một dịch vụ có thể tái sử dụng: tổng hợp Customer Profile, segment, score và feature; sinh Recommendation rule-based có thể giải thích; cung cấp Customer Intelligence API có version; và bàn giao contract, tài liệu cùng gói chạy để Team C tích hợp vào AI Concierge.
- **Kết quả cần đạt:** Team C gọi thành công Customer Intelligence API, hiển thị summary hoặc recommendation hợp lệ trong AI Concierge và truy được lý do từ rule, segment, score cùng feature đã áp dụng; thay đổi rule hợp lệ trong YAML hoặc JSON làm thay đổi kết quả mà không sửa source code.
- **Quy ước trạng thái:** Task bắt buộc bắt đầu ở `BACKLOG`; chỉ chuyển sang `TODO` khi phụ thuộc và đầu vào đã sẵn sàng. Việc bật authentication phụ thuộc vào xác nhận hỗ trợ từ Team A; trong khi chờ xác nhận, Team B vẫn tiếp tục đặc tả và triển khai route, response, Swagger cùng Error Handling.

### Bối cảnh

Sprint 2 đã tạo Customer Profile, Customer Feature Dataset, Customer Segmentation, Customer Score Dataset, Customer Insight API và Dashboard. Các đầu ra này hiện hỗ trợ phân tích nhưng chưa tạo thành một contract dịch vụ thống nhất để AI Agent, Marketing, CRM hoặc ứng dụng khác hỏi khách hàng thuộc nhóm nào, có khả năng quay lại hay không, nên gợi ý sản phẩm nào và có nên gửi ưu đãi hay không. Sprint 3 đóng gói các năng lực đó thành Customer Intelligence Platform v1.0, trong đó Recommendation phải giải thích được và Business Rule không được hardcode trong source code.

### Phạm vi

- Cung cấp ba API chính thức cho customer summary, insight và recommendation, với public route có version: `GET /v1/customer/{id}/summary`, `GET /v1/customer/{id}/insight` và `GET /v1/customer/{id}/recommendation`.
- Tổng hợp Customer Profile, segment, Recency/Frequency/Monetary/Engagement score và các feature liên quan thành Insight Summary nhất quán.
- Thiết kế Recommendation Strategy rule-based, schema rule YAML hoặc JSON, precedence, fallback và explanation.
- Xây Rule Processor tất định, Recommendation Pipeline và Recommendation Dataset có thể tái lập.
- Hoàn thiện Swagger, API Guide, Error Handling, Dashboard có recommendation/explanation và authentication khi Team A xác nhận hỗ trợ.
- Kiểm thử contract với Team C; Team C phải gọi API thành công và hiển thị kết quả trong AI Concierge.
- Bàn giao Integration Guide, Rule Document, Business Definition, README, Docker, Demo Video 5 phút và slide giới thiệu sản phẩm.

### Ngoài phạm vi

- Recommendation bằng Machine Learning, Collaborative Filtering, Ranking Model hoặc Learning-to-Rank; Sprint 3 sử dụng chiến lược rule-based có thể giải thích.
- Tự suy luận persona khi Customer Feature Dataset chưa có feature hỗ trợ. Mỗi persona phải thuộc đúng một trong hai tập `supported_personas` hoặc `excluded_personas`; production rule chỉ được tham chiếu persona trong `supported_personas`.
- Rule-management UI production, Recommendation History production, A/B testing production hoặc đo Precision@K/Recall@K/NDCG trên dữ liệu thực; các ý tưởng này chỉ là Bonus Challenge `P2 / DEFERRED`.
- Thay đổi contract hoặc truy cập trực tiếp database của Team A. Team B tiếp tục tiêu thụ dữ liệu qua API và dataset đã bàn giao.

## Đầu ra API và contract nền tảng

| API logic chính thức | Public route v1.0 | Nội dung bắt buộc |
|---|---|---|
| `GET /customer/{id}/summary` | `GET /v1/customer/{id}/summary` | Profile rút gọn, segment, tổng score, favorite hotel/location, last booking, recommendation chính và explanation rút gọn |
| `GET /customer/{id}/insight` | `GET /v1/customer/{id}/insight` | Profile, segment và explanation, Recency/Frequency/Monetary/Engagement score, feature/as-of date và rule/formula version |
| `GET /customer/{id}/recommendation` | `GET /v1/customer/{id}/recommendation` | Một hoặc nhiều recommendation theo contract, thứ tự ưu tiên tất định, `rule_id`, `rule_version`, evidence và explanation cho từng recommendation |

`summary`, `insight` và `recommendation` phải dùng cùng customer snapshot, as-of date và phiên bản dữ liệu/rule. Tên route logic trong Sprint Book được giữ làm contract chức năng; mọi client tích hợp v1.0 sử dụng route public dưới `/v1`.

## Kiến trúc mục tiêu

```text
Team A APIs
    -> Sprint 2 Customer Profile + Customer Feature Dataset
    -> Segment + Customer Score
    -> YAML/JSON Rule Loader + Validator
    -> Deterministic Rule Processor
    -> Recommendation Pipeline + Recommendation Dataset
    -> Customer Intelligence API v1 + Dashboard
    -> Team C AI Concierge
```

Customer Profile, Customer Feature Dataset và Customer Score Dataset là nguồn chuẩn; Customer Intelligence API không đọc trực tiếp database Team A. Rule Loader kiểm tra schema trước khi Rule Processor chạy. Rule Processor áp dụng rule theo `priority` rồi `rule_id`, tạo Recommendation cùng explanation, và Recommendation Dataset là nguồn đối chiếu cho API, Dashboard và kiểm thử Team C.

## Đầu vào bắt buộc từ Sprint 2

| Đầu vào | Nguồn | Mục đích sử dụng bắt buộc |
|---|---|---|
| Customer Profile | Sprint 2 / Sprint 1 | Identity và thuộc tính profile cho summary, insight và truy vết customer |
| Customer Feature Dataset | Sprint 2 / Sprint 1 | Feature đã định nghĩa để đánh giá điều kiện Recommendation |
| Customer Segmentation và Rule Definition | `S2-DOC-02` | Segment, precedence và explanation làm evidence cho Recommendation |
| Customer Score Dataset và Score Formula | `S2-DATA-03`, `S2-DOC-03` | Recency, Frequency, Monetary, Engagement, tổng score và as-of date |
| Customer Insight API và API Usage | `S2-ANL-02`, `S2-DOC-01` | Contract hiện có cần hợp nhất và giữ nhất quán trong API v1.0 |
| Dashboard và Sprint 2 Validation Report | `S2-ANL-03`, `S2-DATA-04` | Màn hình cần hoàn thiện và giới hạn chất lượng dữ liệu cần kiểm soát |
| Xác nhận authentication của Team A | Team A, nếu có | Chọn cơ chế authentication tương thích; thiếu xác nhận không chặn route, response, Swagger hoặc Error Handling |

## Contract Business Rule

Rule production được lưu bằng YAML hoặc JSON và tối thiểu tuân theo schema logic sau; hai định dạng phải biểu diễn cùng một contract:

```yaml
version: "1.0"
supported_personas:
  - "VIP"
excluded_personas:
  - persona: "New Customer"
    missing_feature_definition: "customer_lifecycle_and_timezone_semantics"
  - persona: "Family"
    missing_feature_definition: "family_travel_signal"
rules:
  - rule_id: "REC-VIP-001"
    enabled: true
    priority: 100
    persona: "VIP"
    conditions:
      all:
        - field: "segment"
          operator: "eq"
          value: "VIP"
    recommendation:
      code: "LUXURY_PACKAGE"
      title: "Luxury Resort Package"
    explanation_template: "Gợi ý {recommendation.title} vì segment = {segment}."
fallback:
  rule_id: "SYSTEM_FALLBACK"
  rule_version: "1.0"
  evidence:
    outcome: "NO_ELIGIBLE_RULE_MATCHED"
    detail: "Không có rule đủ điều kiện nào khớp customer."
  recommendation:
    code: "GENERAL_OFFER"
    title: "Ưu đãi phổ thông"
  explanation_template: "Áp dụng {recommendation.title} vì không có rule đủ điều kiện nào khớp customer."
  explanation: "Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer."
```

- Mỗi rule bắt buộc có `rule_id` duy nhất, `enabled`, `priority`, `conditions`, `recommendation.code`, `recommendation.title` và `explanation_template`; output sau khi render bắt buộc có `explanation`; toàn bộ rule set có `version`.
- Mỗi persona phải xuất hiện trong đúng một tập: `supported_personas` hoặc `excluded_personas`, không được có mặt ở cả hai. Một persona chỉ thuộc `supported_personas` khi feature definition đã được phê duyệt và có đủ tên feature, nguồn, công thức, kiểu dữ liệu, null policy cùng tiêu chí kiểm tra chất lượng; thiếu bất kỳ thành phần nào thì persona phải thuộc `excluded_personas` kèm thành phần còn thiếu. Production rule chỉ được dùng persona trong `supported_personas`.
- Operator được hỗ trợ phải được liệt kê trong Rule Document; field phải tồn tại trong Customer Profile, Customer Feature Dataset, Customer Score Dataset hoặc segment contract đã phê duyệt.
- Precedence được sắp theo `priority` giảm dần rồi `rule_id` tăng dần để phá hòa. Với cùng input snapshot và cùng rule version, thứ tự và nội dung output phải giống nhau.
- Fallback bắt buộc là một recommendation contract hoàn chỉnh: `rule_id` cố định `SYSTEM_FALLBACK`, `rule_version` bằng `version` của active ruleset, `evidence.outcome` bằng `NO_ELIGIBLE_RULE_MATCHED`, evidence mô tả không có rule đủ điều kiện nào khớp, `explanation_template`, explanation đã render, cùng `recommendation.code` và `recommendation.title`. Với cùng input và active ruleset, fallback output phải tất định.
- Rule malformed, trùng `rule_id`, operator không hỗ trợ, field không được định nghĩa, persona không thuộc `supported_personas`, persona xuất hiện ở cả hai tập hoặc fallback thiếu metadata bắt buộc làm toàn bộ cấu hình bị từ chối trước khi phát hành; hệ thống giữ phiên bản hợp lệ gần nhất, ghi validation error rõ đường dẫn field và không trả kết quả từ cấu hình lỗi dưới dạng thành công.
- Khi một customer thiếu feature mà một rule hợp lệ yêu cầu, Rule Processor không coi điều kiện là `true`: rule đó được đánh dấu `NOT_EVALUATED_MISSING_FEATURE`, ghi tên feature thiếu trong validation/explanation metadata và tiếp tục theo precedence. Nếu không còn rule đánh giá được hoặc khớp, Processor trả fallback hoàn chỉnh với `rule_id = SYSTEM_FALLBACK`, `rule_version` của active ruleset, evidence `NO_ELIGIBLE_RULE_MATCHED`, recommendation code/title và explanation đã render; không tự suy diễn hay điền giá trị làm thay đổi ý nghĩa nghiệp vụ.
- VIP có thể thuộc `supported_personas` dựa trên segment chính thức của Sprint 2. New Customer chỉ được chuyển vào `supported_personas` sau khi Team A xác nhận `created_at` là profile lifecycle canonical, timezone và semantics lịch sử đủ để đánh giá rule; trước thời điểm đó phải thuộc `excluded_personas`. Family, Business Traveler và Golf Lover chỉ thuộc `supported_personas` khi có feature definition hoàn chỉnh đã được phê duyệt; nếu thiếu bất kỳ thành phần bắt buộc nào, persona phải thuộc `excluded_personas`. Hai tập loại trừ nhau và production rule không được tham chiếu `excluded_personas`.

## Backlog task

Mỗi task có đúng một người phụ trách chịu trách nhiệm chính. Người review được ghi riêng và không thay thế người phụ trách. Mọi dependency trong một task là duy nhất và phải hoàn thành hoặc được chấp thuận theo Định nghĩa Sẵn sàng trước khi task chuyển sang `TODO`.

### Recommendation Strategy và Rule Engine Design

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S3-C360-01` | Định nghĩa Recommendation Strategy rule-based có thể giải thích. | Cao Đặng Quốc Vương | P0 | Customer Profile, Customer Feature Dataset, Customer Segmentation và Customer Score của Sprint 2 | [Recommendation Strategy v1.0](../docs/sprint3/vuong020304/recommendation_strategy_v1.md) và ma trận persona-to-offer | Strategy nêu mục tiêu, input, output, as-of date, cách xếp hạng và fallback; có ví dụ VIP -> Luxury Resort Package và New Customer -> Welcome Promotion; Family -> Family Combo, Business Traveler -> Business Package và Golf Lover -> Golf Package chỉ được đưa vào khi persona thuộc `supported_personas`, nếu không phải thuộc `excluded_personas`; hai tập loại trừ nhau, mỗi persona được hỗ trợ có feature definition hoàn chỉnh đã phê duyệt và mỗi recommendation truy được về segment, score, feature cùng lý do nghiệp vụ. New Customer nằm trong `excluded_personas`; Welcome Promotion chỉ là conditional draft và không nằm trong ma trận production cho đến khi Team A xác nhận lifecycle/timezone. | DONE |
| `S3-C360-02` | Định nghĩa schema rule YAML hoặc JSON và precedence. | Cao Đặng Quốc Vương | P0 | `S3-C360-01`, `S2-DOC-02`, `S2-DOC-03` | [Rule schema](../docs/sprint3/vuong020304/recommendation_rule_schema.md), [YAML rules](../docs/sprint3/vuong020304/recommendation_rules_v1.yaml) và [JSON rules](../docs/sprint3/vuong020304/recommendation_rules_v1.json), đặc tả precedence/fallback | Schema bao gồm `version`, `supported_personas`, `excluded_personas`, `rule_id`, `enabled`, `priority`, `persona`, `conditions`, `recommendation` và `explanation_template`; quy định operator, kiểu dữ liệu, uniqueness, versioning, precedence `priority DESC, rule_id ASC`, malformed rule và missing feature; fallback có `SYSTEM_FALLBACK`, active `rule_version`, evidence `NO_ELIGIBLE_RULE_MATCHED`, explanation template/output và recommendation code/title; YAML và JSON biểu diễn được cùng contract mà không cần sửa source code. | DONE |
| `S3-C360-03` | Review và kiểm thử Recommendation Business Rule. | Cao Đặng Quốc Vương | P0 | `S3-C360-02`, `S3-DATA-03` | [Recommendation Rule Review](../docs/sprint3/vuong020304/recommendation_rule_review.md) và [contract test](../tests/contract/test_sprint3_recommendation_rule_review.py); bộ kịch bản rule và biên bản quyết định nghiệp vụ | Có test đạt/không đạt và điều kiện biên cho mọi rule production, xung đột precedence, fallback hoàn chỉnh, malformed rule và feature thiếu; xác nhận `supported_personas` và `excluded_personas` loại trừ nhau, production rule chỉ dùng persona được hỗ trợ; VIP cùng mọi persona trong `supported_personas` có ví dụ đầu-cuối; New Customer có ví dụ đầu-cuối theo nhánh fallback/review-only, không phải production mapping, và gate lifecycle/timezone vẫn mở; kết quả thực tế khớp Strategy và explanation không chỉ nêu tên package. Focused verification: `pytest tests/contract/test_sprint3_recommendation_rule_review.py -q`; full acceptance evidence: RR-01 đến RR-10, năm production rule, New Customer exclusion/fallback, missing-feature trace, precedence/tie-break, malformed/duplicate/operator/undefined-field/persona-partition/template/reload rejection và published-artifact validation, được ghi trong review artifact tại các mục `Bằng chứng tự động` và `Supplemental evidence for RR-07 and RR-10`. | DONE |
| `S3-INT-01` | Thống nhất Customer Intelligence API contract với Team C. | Cao Đặng Quốc Vương | P0 | `S3-C360-01`, contract Customer Insight API Sprint 2 | [Customer Intelligence API Contract v1.0](../docs/sprint3/vuong020304/customer_intelligence_api_contract_v1.md), [Biên bản Team B - Team C](../docs/sprint3/vuong020304/team_c_api_contract_alignment.md), [OpenAPI mock](../team-c-api-contract/openapi.yaml) | API v1 công bố ba route `/v1/customer/{id}/summary`, `/v1/customer/{id}/insight`, `/v1/customer/{id}/recommendation`; Team C xác nhận chỉ tích hợp summary và recommendation trong đợt đầu; contract chốt `id`, field summary/insight/recommendation/explanation, mã trạng thái, envelope `{data, meta, error}`, timeout, retry và authentication conditional; fixture kiểm thử có match, Churn Risk, fallback, `400`, `404`, `409`; các điểm chưa thống nhất được ghi rõ, không để lại nội dung mơ hồ chặn integration. | DONE |

**Người review:** Nguyễn Tuấn Minh review khả năng biểu diễn contract qua API và Swagger; Nguyễn Khánh Toàn review field nguồn, khả năng đánh giá điều kiện và tính tất định của rule.

### Recommendation Pipeline và Data Validation

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S3-DATA-01` | Triển khai YAML/JSON Rule Processor tất định. | Nguyễn Khánh Toàn | P0 | `S3-C360-02` | Rule Loader, validator và Rule Processor | Processor đọc được YAML và JSON theo cùng schema, không chứa Business Rule hardcode; validate toàn bộ cấu hình trước khi activate, bao gồm hai tập persona loại trừ nhau và production rule chỉ dùng `supported_personas`; malformed rule, gồm `explanation_template` rỗng hoặc chỉ có khoảng trắng, trả validation error có `rule_id` hoặc đường dẫn field, không activate cấu hình lỗi và giữ phiên bản hợp lệ gần nhất; bộ test phải chứng minh template rỗng bị từ chối; missing feature tạo `NOT_EVALUATED_MISSING_FEATURE` rồi áp dụng rule kế tiếp; khi không có rule đủ điều kiện khớp, trả fallback tất định gồm `SYSTEM_FALLBACK`, active `rule_version`, evidence `NO_ELIGIBLE_RULE_MATCHED`, explanation và recommendation code/title. Implementation và acceptance tests đã hoàn tất; full repository verification đạt `886 passed`. | DONE |
| `S3-DATA-02` | Xây Recommendation Pipeline và Recommendation Dataset. | Nguyễn Khánh Toàn | P0 | `S3-DATA-01` | Recommendation Pipeline có thể tái lập và Recommendation Dataset | Pipeline đọc Customer Profile/Feature/Score cùng một snapshot và rule version; mỗi dòng output, kể cả fallback, có tối thiểu `customer_id`, `recommendation_code`, `recommendation_title`, rank, `rule_id`, `rule_version`, as-of date, evidence và explanation; fallback dùng `SYSTEM_FALLBACK`, active ruleset version và evidence nêu không có rule đủ điều kiện nào khớp; số dòng input/output/quarantine được đối soát, chạy lại từ cùng input/config cho cùng thứ tự và checksum hoặc bằng chứng tương đương. Implementation và integration tests đã hoàn tất; full repository verification đạt `886 passed`. | DONE |
| `S3-DATA-03` | Kiểm tra rule coverage, rule lỗi, feature thiếu và tính nhất quán output. | Nguyễn Khánh Toàn | P0 | `S3-DATA-02` | Recommendation Validation Report và fixture kiểm thử | Báo cáo kiểm tra Recommendation Dataset/output đã được sinh, gồm tỷ lệ customer khớp từng rule/fallback cùng `supported_personas`/`excluded_personas`; kiểm thử hai tập persona chồng lấp, production rule dùng persona bị loại, rule malformed, trùng ID, operator không hỗ trợ, field chưa định nghĩa, feature thiếu, nhiều rule cùng khớp và không rule nào khớp; fallback phải đủ `SYSTEM_FALLBACK`, active `rule_version`, evidence `NO_ELIGIBLE_RULE_MATCHED`, explanation và recommendation code/title; không có recommendation thiếu metadata/explanation, output sai precedence hoặc bản ghi trùng ngoài contract. | DONE |
| `S3-DATA-04` | Chứng minh thay đổi rule có hiệu lực mà không sửa source code. | Nguyễn Khánh Toàn | P0 | `S3-DATA-02`, `S3-C360-03` | [Bằng chứng reload rule và so sánh output trước/sau](../docs/sprint3/toan/s3_data_04_rule_reload_evidence.md) | Thay đổi một recommendation hoặc priority trong file YAML/JSON hợp lệ, tăng `version`, chạy lại cùng input và quan sát output thay đổi đúng phạm vi dự kiến; Git diff source code không có thay đổi để kích hoạt rule; rollback về rule version trước khôi phục output cũ; cấu hình lỗi không thay thế phiên bản đang hoạt động. Focused acceptance và regression suite liên quan đạt `145 passed`. | DONE |

**Người review:** Cao Đặng Quốc Vương review rule coverage, fallback và explanation; Nguyễn Tuấn Minh review schema Recommendation Dataset phục vụ API và Dashboard.

### Customer Intelligence API, Dashboard và API Documentation

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S3-ANL-01` | Đặc tả các endpoint summary, insight và recommendation có version. | Nguyễn Tuấn Minh | P0 | `S3-INT-01`, `S3-C360-02` | Customer Intelligence API v1.0 specification | Đặc tả đủ `GET /v1/customer/{id}/summary`, `GET /v1/customer/{id}/insight`, `GET /v1/customer/{id}/recommendation` và ánh xạ tới route logic chính thức không version; mỗi endpoint có request, response field/type, example, status code, error envelope, data/rule version và as-of date; mọi recommendation trả `rule_id`, `rule_version`, evidence và explanation; response fallback dùng `SYSTEM_FALLBACK`, active ruleset version, evidence `NO_ELIGIBLE_RULE_MATCHED`, explanation cùng recommendation code/title; quy tắc tương thích trong `/v1` và điều kiện tạo version mới được ghi rõ. | DONE |
| `S3-ANL-02` | Triển khai response Customer Intelligence API và Error Handling. | Nguyễn Tuấn Minh | P0 | `S3-ANL-01`, `S3-DATA-02` | Customer Intelligence API v1.0 chạy được | Ba endpoint tuân thủ specification và dùng cùng snapshot; ID hợp lệ trả đủ field, kể cả metadata/explanation của fallback, ID không tồn tại trả `404`, request sai trả `400`, lỗi cấu hình/dữ liệu không thể phục vụ trả error code phù hợp thay vì response thành công sai; error envelope có `code`, `message`, `request_id` và không lộ dữ liệu nhạy cảm; chỉ bật authentication sau khi Team A xác nhận cơ chế hỗ trợ, còn route, response và Error Handling vẫn được triển khai độc lập trong thời gian chờ xác nhận. | DONE |
| `S3-ANL-03` | Phát hành Swagger và API Guide. | Nguyễn Tuấn Minh | P0 | `S3-ANL-02` | Swagger/OpenAPI và API Guide v1.0 | Swagger mô tả ba endpoint, schema, example, status/error code, version và security scheme khi được hỗ trợ; API Guide có lệnh gọi và response mẫu, cách đọc explanation, xử lý lỗi, versioning và authentication có điều kiện; nếu Team A xác nhận hỗ trợ authentication thì cấu hình và contract tương thích được ghi rõ, còn thiếu xác nhận không chặn Swagger/API Guide; contract trong Swagger, Guide và API chạy thực tế khớp nhau; Team C có thể gọi fixture theo tài liệu mà không cần Team B giải thích bằng lời. | DONE |
| `S3-ANL-04` | Hoàn thiện Dashboard với Recommendation và explanation. | Nguyễn Tuấn Minh | P0 | `S3-DATA-02`, `S3-ANL-02` | Dashboard Customer Intelligence v1.0 | Giữ các màn hình Segment Distribution, Revenue Distribution và VIP List của Sprint 2; bổ sung recommendation distribution và customer detail hiển thị recommendation, `rule_id`, segment/score/feature evidence cùng explanation; Dashboard dùng dữ liệu hiện hành, hiển thị as-of date/rule version và khớp Recommendation Dataset/API trên fixture đại diện sau khi refresh. | DONE |

**Người review:** Cao Đặng Quốc Vương review ngữ nghĩa response, explanation và tính hữu ích của Dashboard; Nguyễn Khánh Toàn review nguồn dữ liệu, version và đối soát với dataset.

### Tích hợp Team C và phát hành

| ID | Task | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S3-INT-02` | Kiểm thử tích hợp Customer Intelligence API với Team C AI Concierge. | Cao Đặng Quốc Vương | P0 | `S3-ANL-02`, `S3-ANL-03`, `S3-INT-01`, `S3-DOC-01` | Bằng chứng kiểm thử tích hợp Team C | Team C sử dụng API Guide và Integration Guide đã phát hành trước khi tích hợp; từ AI Concierge, Team C gọi thành công endpoint đã thống nhất bằng customer fixture, nhận response hợp lệ và hiển thị ít nhất summary hoặc recommendation cùng explanation cho người dùng; lưu request/response đã khử dữ liệu nhạy cảm, thời điểm, version và ảnh chụp/kết quả hiển thị; lỗi contract được xử lý và kiểm thử lại thành công. | BACKLOG |
| `S3-INT-03` | Xác minh bản phát hành Customer Intelligence Platform v1.0 đầu-cuối. | Cao Đặng Quốc Vương | P0 | `S3-INT-02`, `S3-ANL-04`, `S3-DOC-01`, `S3-DOC-02`, `S3-DOC-03`, `S3-DOC-04`, `S3-DOC-05`, `S3-DOC-06`, `S3-DOC-07` | Release checklist và biên bản xác minh v1.0 | Từ input Sprint 2, quy trình validate rule, sinh Recommendation Dataset, phục vụ ba API, refresh Dashboard và gọi từ Team C chạy đầu-cuối; mọi release artifact mở được và khớp version; Product Quality checklist đạt; P0/P1 không còn lỗi chặn; bằng chứng PR review/merge và giới hạn đã biết được liên kết trong release checklist. | BACKLOG |
| `S3-DOC-01` | Viết Integration Guide cho Team C. | Cao Đặng Quốc Vương | P0 | `S3-INT-01`, `S3-ANL-03` | [Team C Integration Guide v1.0](../docs/sprint3/vuong020304/team_c_integration_guide_v1.md); [contract test](../tests/contract/test_sprint3_team_c_integration_guide.py) | Hướng dẫn nêu base URL/version, endpoint, request/response, authentication nếu có, timeout, retry an toàn, error handling, fixture và luồng hiển thị trong AI Concierge; Team C review và xác nhận tài liệu đủ thông tin để bắt đầu tích hợp. Khả năng hoàn thành tích hợp chỉ dựa trên Guide và API Guide được nghiệm thu tại `S3-INT-02`. | DONE (theo chỉ đạo owner; bằng chứng AI Concierge thuộc `S3-INT-02`) |
| `S3-DOC-02` | Phát hành Rule Document. | Cao Đặng Quốc Vương | P0 | `S3-C360-03`, `S3-DATA-04` | [Rule Document v1.0](../docs/sprint3/vuong020304/recommendation_rule_document_v1.md); [contract test](../tests/contract/test_sprint3_rule_document.py) | Tài liệu chứa schema YAML/JSON, operator, mọi rule production, precedence, fallback hoàn chỉnh, version/reload/rollback, lỗi malformed và missing feature; giải thích rule cùng lý do chọn; VIP, Family, Business Traveler, New Customer và Golf Lover mỗi persona thuộc đúng một trong `supported_personas` hoặc `excluded_personas`, persona được hỗ trợ có feature definition hoàn chỉnh và production rule chỉ dùng `supported_personas`; nội dung khớp cấu hình chạy thực tế. | DONE |
| `S3-DOC-03` | Phát hành Business Definition. | Cao Đặng Quốc Vương | P0 | `S3-C360-01`, `S3-ANL-01` | [Business Definition v1.0](../docs/sprint3/vuong020304/business_definition_v1.md); [contract test](../tests/contract/test_sprint3_business_definition.py) | Định nghĩa summary, insight, recommendation, persona, recommendation code, rank, evidence, explanation, segment, score, feature, as-of date và version; nêu nguồn, ý nghĩa, null policy và giới hạn sử dụng; Marketing, CRM và Team C diễn giải cùng một response theo cùng định nghĩa. | REVIEW |
| `S3-DOC-04` | Hoàn thiện README phát hành. | Nguyễn Tuấn Minh | P1 | `S3-ANL-03`, `S3-DOC-01`, `S3-DOC-02`, `S3-DOC-03` | README Customer Intelligence Platform v1.0 | README mô tả kiến trúc, prerequisite, cấu hình, cách chạy local/Docker, nạp rule, khởi động API/Dashboard, liên kết Swagger và toàn bộ tài liệu, chạy smoke test và xử lý lỗi thường gặp; người đọc mới chạy được luồng demo theo tài liệu. | BACKLOG |
| `S3-DOC-05` | Đóng gói Customer Intelligence Platform bằng Docker. | Nguyễn Khánh Toàn | P0 | `S3-DATA-02`, `S3-ANL-02` | Docker packaging và hướng dẫn chạy | Build image thành công từ source đã review; cấu hình endpoint, rule path và secret được truyền ngoài image; container khởi động API, đọc rule hợp lệ, có health check và phục vụ smoke call `/v1/customer/{id}/summary`; không chứa credential hoặc dữ liệu nhạy cảm; README ghi lệnh build/run và version image. | BACKLOG |
| `S3-DOC-06` | Sản xuất Demo Video 5 phút. | Nguyễn Tuấn Minh | P1 | `S3-INT-02`, `S3-ANL-04`, `S3-DOC-05` | Demo Video dài không quá 5 phút | Video giới thiệu bài toán, kiến trúc, summary/insight, recommendation có explanation, Dashboard, thay rule không sửa source code và kết quả Team C AI Concierge; hình/âm thanh đọc được, không lộ dữ liệu nhạy cảm, nêu rõ version và không vượt quá 5 phút. | BACKLOG |
| `S3-DOC-07` | Hoàn thiện slide giới thiệu sản phẩm và Sprint Review. | Cao Đặng Quốc Vương | P1 | `S3-C360-03`, `S3-INT-02`, `S3-DOC-03` | Product slides | Slide trình bày business problem, kiến trúc tổng thể, deliverable v1.0, Business Rule được chọn và lý do, explainability, demo Team C, giới hạn rule-based, kết quả Product Quality và roadmap v2.0; số liệu và ví dụ khớp release đã xác minh. | BACKLOG |

**Người review:** Nguyễn Tuấn Minh review Integration Guide, contract hiển thị, release narrative và tính đầy đủ của bộ bàn giao; Cao Đặng Quốc Vương review khả năng vận hành Docker/README; Nguyễn Khánh Toàn review Demo Video và `S3-DOC-07`. Người phụ trách không tự xác nhận phần review bắt buộc của task mình.

## Danh sách kiểm tra Product Quality

- [ ] Public API sử dụng `/v1`; quy tắc tương thích và điều kiện tạo version mới được ghi trong API specification và API Guide.
- [ ] Swagger/OpenAPI khớp ba endpoint summary, insight và recommendation đang chạy, bao gồm request, response, example và error code.
- [ ] Error Handling phân biệt request sai, customer không tồn tại, rule/config không hợp lệ và lỗi dịch vụ; error envelope không lộ dữ liệu nhạy cảm.
- [ ] Authentication chỉ được bật sau khi Team A xác nhận hỗ trợ và cung cấp contract tương thích; trong thời gian chờ xác nhận, route, response, Swagger và Error Handling vẫn được hoàn thiện độc lập.
- [ ] Rule được đọc từ YAML hoặc JSON, có schema/version, không hardcode và có thể reload/rollback mà không sửa source code.
- [ ] Rule Processor cho output tất định theo `priority DESC, rule_id ASC`; malformed rule không được activate, missing feature không được coi là điều kiện đúng, và fallback luôn trả `SYSTEM_FALLBACK`, active `rule_version`, evidence `NO_ELIGIBLE_RULE_MATCHED`, explanation cùng recommendation code/title.
- [ ] Mọi recommendation có `rule_id`, rule version, evidence và explanation dựa trên segment, score hoặc feature thực tế.
- [ ] `supported_personas` và `excluded_personas` loại trừ nhau; mọi persona được hỗ trợ có feature definition hoàn chỉnh đã phê duyệt, mọi persona thiếu bất kỳ thành phần định nghĩa nào thuộc `excluded_personas`, và production rule chỉ dùng `supported_personas`.
- [ ] Recommendation Dataset, API và Dashboard dùng cùng snapshot/as-of date/rule version và cho kết quả nhất quán.
- [ ] Team C gọi API thành công và AI Concierge hiển thị kết quả hợp lệ cùng explanation.
- [ ] README, API Guide, Integration Guide, Rule Document, Business Definition, Docker, Demo Video 5 phút và product slides tồn tại, mở được và khớp release version.
- [ ] Pull Request được review, mọi phát hiện chặn phát hành được xử lý và thay đổi được merge thành công vào `develop`.

## Định nghĩa Hoàn thành Sprint

Sprint 3 chỉ được đánh dấu `DONE` khi đáp ứng tất cả điều kiện sau:

- Recommendation Strategy, Rule Document, YAML/JSON schema, precedence, fallback hoàn chỉnh và Business Definition đã được phê duyệt; Business Rule không bị hardcode trong source code.
- Rule Processor và Recommendation Pipeline tạo Recommendation Dataset có thể tái lập, tất định; malformed rule, missing feature và output lỗi được xử lý đúng contract; fallback trong dataset/API luôn có `SYSTEM_FALLBACK`, active `rule_version`, evidence `NO_ELIGIBLE_RULE_MATCHED`, explanation cùng recommendation code/title.
- Ba endpoint `GET /v1/customer/{id}/summary`, `GET /v1/customer/{id}/insight` và `GET /v1/customer/{id}/recommendation` hoạt động, có Error Handling, Swagger và version rõ ràng.
- Mọi recommendation có explanation dựa trên segment, score, feature hoặc rule; `supported_personas` và `excluded_personas` loại trừ nhau, persona thiếu bất kỳ thành phần feature definition bắt buộc nào phải thuộc `excluded_personas`, và production rule chỉ dùng `supported_personas`.
- Dashboard hoàn thiện hiển thị Recommendation và explanation, khớp API cùng Recommendation Dataset.
- Team C gọi Customer Intelligence API thành công và hiển thị kết quả hợp lệ trong AI Concierge; đây là điều kiện bắt buộc, không thể miễn trừ bằng demo nội bộ Team B.
- Authentication được triển khai và tài liệu hóa khi Team A xác nhận hỗ trợ; nếu Team A không hỗ trợ hoặc chưa cung cấp contract, quyết định chưa bật được ghi rõ và không cản trở việc hoàn thiện các contract API độc lập.
- README, API Guide, Integration Guide, Rule Document, Business Definition, Docker, Demo Video 5 phút và product slides đã được lưu trong workspace và kiểm tra mở/chạy được.
- Danh sách Product Quality đạt; luồng Sprint 2 input -> Rule Processor -> Recommendation Dataset -> API/Dashboard -> Team C chạy đầu-cuối.
- Tất cả tiêu chí nghiệm thu P0/P1 đều đạt; Pull Request được review và merge thành công vào `develop`.

## Demo Sprint Review

Sử dụng dữ liệu đại diện, không nhạy cảm và giới hạn demo trong khoảng 45 phút:

1. **Customer Summary và Insight:** Gọi `GET /v1/customer/1001/summary` rồi `GET /v1/customer/1001/insight`; trình bày Profile, segment, score, favorite hotel/location, last booking, as-of date và chứng minh hai response dùng cùng snapshot.
2. **Recommendation có thể giải thích:** Gọi `GET /v1/customer/1001/recommendation`; trình bày recommendation, rank, `rule_id`, evidence và explanation, sau đó truy vết về YAML/JSON rule cùng feature thực tế. Nếu demo Family, Business Traveler hoặc Golf Lover, phải chỉ ra feature definition đã phê duyệt; nếu không, trình bày quyết định loại trừ.
3. **Tích hợp Team C:** Từ AI Concierge, Team C gọi Customer Intelligence API và hiển thị câu trả lời sử dụng summary hoặc recommendation cùng explanation; trình bày request/response đã khử dữ liệu nhạy cảm và version contract.
4. **Thay đổi Business Rule:** Thay recommendation hoặc priority của rule VIP trong YAML/JSON, tăng rule version, reload và gọi lại cùng customer để chứng minh kết quả thay đổi đúng dự kiến mà source code không đổi; sau đó rollback và xác nhận output cũ được khôi phục.

## Đầu ra Sprint Retrospective

- **Kiến trúc tổng thể:** Trình bày luồng Team A APIs -> Customer Profile/Feature Dataset -> Segment/Score -> Recommendation -> Customer Intelligence API -> Team C, bao gồm ranh giới ownership và version contract.
- **Rule đã chọn và lý do:** Liệt kê Business Rule production, persona/offer được hỗ trợ, precedence/fallback và lý do nghiệp vụ; nêu rõ persona bị loại vì thiếu feature.
- **Giới hạn của rule-based:** Phân tích độ phụ thuộc vào threshold/feature, chi phí bảo trì rule, khả năng bao phủ và hạn chế cá nhân hóa; không mô tả rule-based như một mô hình AI tự học.
- **Roadmap v2.0:** Đề xuất có thứ tự ưu tiên cho Collaborative Filtering, Ranking Model hoặc Learning-to-Rank, đo lường Recommendation, feedback loop và quản trị rule; mỗi đề xuất nêu dữ liệu/điều kiện cần trước khi đầu tư.

## Thử thách bonus đã hoãn

Các hạng mục này là tùy chọn, không được làm chậm công việc P0 và chỉ có thể bắt đầu sau khi đạt Sprint DoD. Mỗi hạng mục có trạng thái khởi tạo `P2 / DEFERRED`.

| ID | Bonus | Người phụ trách | Mức độ ưu tiên | Phụ thuộc | Sản phẩm bàn giao | Tiêu chí nghiệm thu | Trạng thái |
|---|---|---|---|---|---|---|---|
| `S3-C360-04` | Thử nghiệm A/B Recommendation Strategy. | Cao Đặng Quốc Vương | P2 | Sprint 3 DoD | Thiết kế thử nghiệm A/B và fixture mô phỏng | Xác định strategy A/B, đơn vị phân nhóm, metric, guardrail và cách gán tất định; dùng dữ liệu mô phỏng, không thay đổi Recommendation Strategy production và nêu rõ điều kiện cần trước khi chạy với người dùng thật. | DEFERRED |
| `S3-DATA-05` | Thêm Recommendation History thử nghiệm. | Nguyễn Khánh Toàn | P2 | Sprint 3 DoD | Schema và pipeline mẫu cho Recommendation History | Lưu được `customer_id`, recommendation, rule/data version, timestamp và outcome mô phỏng; có retention/privacy note, truy vết được lịch sử mà không thay đổi contract v1.0 hoặc lưu dữ liệu nhạy cảm ngoài phạm vi phê duyệt. | DEFERRED |
| `S3-ANL-05` | Đánh giá Precision@K, Recall@K và NDCG trên dữ liệu giả lập. | Nguyễn Tuấn Minh | P2 | Sprint 3 DoD, `S3-DATA-05` | Báo cáo đánh giá Recommendation mô phỏng | Định nghĩa relevance label, tập dữ liệu giả lập, giá trị K, công thức và baseline; kết quả Precision@K, Recall@K, NDCG tái lập được và ghi rõ không đại diện hiệu quả production khi chưa có feedback thực. | DEFERRED |
| `S3-ANL-06` | Xây prototype giao diện quản trị Rule Engine. | Nguyễn Tuấn Minh | P2 | Sprint 3 DoD, `S3-C360-02` | Prototype rule-management UI | Prototype xem/sửa rule theo schema, validate trước khi lưu và hiển thị version/error; không cần production authentication, audit hoặc deployment, không được ghi trực tiếp cấu hình production và được gắn nhãn rõ là prototype. | DEFERRED |
