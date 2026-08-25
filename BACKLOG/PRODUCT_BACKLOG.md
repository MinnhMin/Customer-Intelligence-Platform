# Product Backlog Customer Intelligence Platform

Đây là chỉ mục theo dõi xuyên ba Sprint. Tiêu chí nghiệm thu chi tiết và mô tả đầy đủ của từng task nằm trong tài liệu Sprint tương ứng.

## Chuỗi Phụ Thuộc Chính

```text
Team A API/Data Dictionary
    -> Customer Profile và Customer Feature Dataset của Sprint 1
    -> Segment, Score, Insight API và Dashboard của Sprint 2
    -> Recommendation, Customer Intelligence API và tích hợp Team C của Sprint 3
```

- Task có phụ thuộc chưa hoàn thành giữ trạng thái `BACKLOG`; task chờ quyết định từ owner ngoài Team B giữ trạng thái `BLOCKED`.
- Bonus Challenge chưa triển khai giữ trạng thái `DEFERRED` và không được làm chậm task bắt buộc; hạng mục hoàn thành được đánh dấu `DONE`.
- Các tiêu chí nghiệm thu chi tiết nằm trong tài liệu Sprint tương ứng.

## Chỉ Mục Task

| ID | Sprint | Epic | Owner | Priority | Deliverable | Dependency | Status |
|---|---|---|---|---|---|---|---|
| `S1-C360-01` | Sprint 1 | Customer 360 | Cao Đặng Quốc Vương | P0 | Phân tích API/Data Dictionary kèm sơ đồ field và ghi chú quan hệ | API contract của Team A, `GET /customers`, `GET /bookings`, Hotel API và Data Dictionary | DONE |
| `S1-C360-02` | Sprint 1 | Customer 360 | Cao Đặng Quốc Vương | P0 | Model Customer 360 và schema Customer Profile | `S1-C360-01` | DONE |
| `S1-C360-03` | Sprint 1 | Customer 360 | Cao Đặng Quốc Vương | P0 | Tài liệu Business Rule cho phân giải identity và dựng profile | `S1-C360-01`, `S1-C360-02` | DONE |
| `S1-C360-04` | Sprint 1 | Customer 360 | Cao Đặng Quốc Vương | P0 | Contract Customer Model và Feature Dataset đã review | `S1-C360-02`, `S1-ANL-02` | DONE |
| `S1-ANL-01` | Sprint 1 | Analytics | Nguyễn Tuấn Minh | P0 | Định nghĩa KPI và Business Metrics | `S1-C360-01` | DONE |
| `S1-ANL-02` | Sprint 1 | Analytics | Nguyễn Tuấn Minh | P0 | Contract Customer Feature Dataset và bảng công thức | `S1-C360-02`, `S1-ANL-01` | DONE |
| `S1-ANL-03` | Sprint 1 | Analytics | Nguyễn Tuấn Minh | P0 | Bằng chứng kiểm tra metric và nhật ký chênh lệch | `S1-ANL-01`, `S1-ANL-02`, `S1-DATA-04` | DONE |
| `S1-DATA-01` | Sprint 1 | Kỹ thuật dữ liệu | Nguyễn Khánh Toàn | P0 | Quy trình nạp API có thể tái lập và snapshot/manifest đầu vào thô | `S1-C360-01` | DONE |
| `S1-DATA-02` | Sprint 1 | Kỹ thuật dữ liệu | Nguyễn Khánh Toàn | P0 | Customer Dataset sạch và các rule chuyển đổi | `S1-DATA-01`, `S1-C360-03` | DONE |
| `S1-DATA-03` | Sprint 1 | Kỹ thuật dữ liệu | Nguyễn Khánh Toàn | P0 | Kết quả kiểm tra và các bản ghi lỗi/bị cách ly | `S1-DATA-01`, `S1-DATA-02` | DONE |
| `S1-DATA-04` | Sprint 1 | Kỹ thuật dữ liệu | Nguyễn Khánh Toàn | P0 | Customer Dataset và Customer Feature Dataset có thể tái lập | `S1-C360-04`, `S1-ANL-02`, `S1-DATA-02`, `S1-DATA-03` | DONE |
| `S1-DATA-05` | Sprint 1 | Kỹ thuật dữ liệu | Nguyễn Khánh Toàn | P0 | Data Quality Report | `S1-DATA-02`, `S1-DATA-03`, `S1-DATA-04` | DONE |
| `S1-INT-01` | Sprint 1 | Tích hợp và tài liệu | Cao Đặng Quốc Vương | P0 | Bằng chứng tích hợp đầu-cuối và bộ tài liệu demo Sprint Review | `S1-DATA-04`, `S1-DATA-05`, `S1-DOC-01` | DONE |
| `S1-DOC-01` | Sprint 1 | Tích hợp và tài liệu | Cao Đặng Quốc Vương | P0 | Customer Dictionary và Business Definition | `S1-C360-03`, `S1-ANL-02`, `S1-DATA-04` | DONE |
| `S1-DOC-02` | Sprint 1 | Tích hợp và tài liệu | Cao Đặng Quốc Vương | P1 | README bàn giao cho Sprint 2 | `S1-DATA-05`, `S1-DOC-01` | DONE |
| `S1-ANL-04` | Sprint 1 | Bonus Analytics | Nguyễn Tuấn Minh | P2 | Đặc tả feature RFM thử nghiệm và đầu ra mẫu | Sprint 1 DoD | DONE |
| `S1-ANL-05` | Sprint 1 | Bonus Analytics | Nguyễn Tuấn Minh | P2 | Định nghĩa Customer Score thử nghiệm và đầu ra mẫu | `S1-ANL-04`, Sprint 1 DoD | DONE |
| `S1-DATA-06` | Sprint 1 | Bonus Kỹ thuật dữ liệu | Nguyễn Khánh Toàn | P2 | Fixture kiểm thử tổng hợp gồm 10.000 customer, có seed | Sprint 1 DoD | DEFERRED |
| `S1-DOC-03` | Sprint 1 | Bonus Tài liệu | Cao Đặng Quốc Vương | P2 | Tài liệu khái niệm và ánh xạ Semantic Layer | `S1-DOC-01`, Sprint 1 DoD | DEFERRED |
| `S2-C360-01` | Sprint 2 | Customer Segmentation | Cao Đặng Quốc Vương | P0 | Segmentation Framework và ma trận precedence/fallback đã phê duyệt | Customer Profile, Customer Feature Dataset, Business Metrics và Data Quality Report của Sprint 1 | DONE |
| `S2-C360-02` | Sprint 2 | Customer Segmentation | Cao Đặng Quốc Vương | P0 | Rule Definition cho sáu segment | `S2-C360-01` | DONE |
| `S2-C360-03` | Sprint 2 | Customer Segmentation | Cao Đặng Quốc Vương | P0 | Logic segmentation đã review và bộ kiểm thử rule | `S2-C360-01`, `S2-C360-02`, `S2-DATA-01` | DONE |
| `S2-C360-04` | Sprint 2 | Customer Segmentation | Cao Đặng Quốc Vương | P0 | Bộ kịch bản kiểm tra và nhật ký kết quả segmentation | `S2-C360-03`, `S2-DATA-03` | DONE |
| `S2-DATA-01` | Sprint 2 | Scoring Pipeline và Data Validation | Nguyễn Khánh Toàn | P0 | Kết quả pre-validation và danh sách dòng đủ điều kiện xử lý | Customer Feature Dataset, Business Metrics và Data Quality Report của Sprint 1; `S2-C360-01` | DONE |
| `S2-DATA-02` | Sprint 2 | Scoring Pipeline và Data Validation | Nguyễn Khánh Toàn | P0 | Scoring pipeline RFM-only có thể tái lập | `S2-DATA-01`, `S2-DOC-03` | DONE |
| `S2-DATA-03` | Sprint 2 | Scoring Pipeline và Data Validation | Nguyễn Khánh Toàn | P0 | Customer Score Dataset đã kiểm tra và tập dòng cách ly | `S2-C360-03`, `S2-DATA-02` | DONE |
| `S2-DATA-04` | Sprint 2 | Scoring Pipeline và Data Validation | Nguyễn Khánh Toàn | P0 | Sprint 2 Validation Report | `S2-DATA-01`, `S2-DATA-03`, `S2-ANL-04` | DONE |
| `S2-ANL-01` | Sprint 2 | Insight API, Analytics và Dashboard | Nguyễn Tuấn Minh | P0 | Approved Customer Insight API specification | Customer Profile; `S2-C360-01`, `S2-DOC-03` | DONE |
| `S2-ANL-02` | Sprint 2 | Insight API, Analytics và Dashboard | Nguyễn Tuấn Minh | P0 | Customer Insight API chạy được | `S2-ANL-01`, `S2-DATA-03` | DONE |
| `S2-ANL-03` | Sprint 2 | Insight API, Analytics và Dashboard | Nguyễn Tuấn Minh | P0 | Dashboard đơn giản chạy được | `S2-DATA-03` | DONE |
| `S2-ANL-04` | Sprint 2 | Insight API, Analytics và Dashboard | Nguyễn Tuấn Minh | P0 | Bằng chứng đối soát API, Dashboard và dataset | `S2-ANL-02`, `S2-ANL-03` | DONE |
| `S2-INT-01` | Sprint 2 | Tích hợp và tài liệu | Cao Đặng Quốc Vương | P0 | Bằng chứng tích hợp đầu-cuối, bằng chứng Team C gọi Customer Insight API và bộ dữ liệu demo Sprint Review | `S2-C360-04`, `S2-DATA-04`, `S2-ANL-04`, `S2-DOC-01`, `S2-DOC-02`, `S2-DOC-03` | DONE |
| `S2-DOC-01` | Sprint 2 | Tích hợp và tài liệu | Nguyễn Tuấn Minh | P1 | API Usage và Dashboard Guide | `S2-ANL-01`, `S2-ANL-02`, `S2-ANL-03` | DONE |
| `S2-DOC-02` | Sprint 2 | Tích hợp và tài liệu | Cao Đặng Quốc Vương | P0 | Rule Definition đã review | `S2-C360-02`, `S2-C360-04` | DONE |
| `S2-DOC-03` | Sprint 2 | Tích hợp và tài liệu | Nguyễn Tuấn Minh | P0 | Approved RFM-only Score Formula draft | Business Metrics của Sprint 1, `S2-C360-01` | DONE |
| `S2-ANL-05` | Sprint 2 | Bonus Analytics | Nguyễn Tuấn Minh | P2 | Báo cáo thử nghiệm K-Means và bảng so sánh | Sprint 2 DoD | DONE |
| `S2-C360-05` | Sprint 2 | Bonus Customer Segmentation | Cao Đặng Quốc Vương | P2 | [Bộ persona thử nghiệm và ánh xạ feature](../docs/sprint2/vuong020304/customer_persona_experiment.md) | Sprint 2 DoD | DONE |
| `S2-ANL-06` | Sprint 2 | Bonus Analytics | Nguyễn Tuấn Minh | P2 | Công thức CLV đơn giản và đầu ra mẫu | Sprint 2 DoD | DONE |
| `S2-C360-06` | Sprint 2 | Bonus Customer Segmentation | Cao Đặng Quốc Vương | P2 | [Rule Engine Experiment](../docs/sprint2/vuong020304/rule_engine_experiment.md) và [JSON config](../docs/sprint2/vuong020304/segmentation_rules_experiment.json) | Sprint 2 DoD, `S2-DOC-02` | DONE |
| `S3-C360-01` | Sprint 3 | Recommendation Strategy và Rule Engine Design | Cao Đặng Quốc Vương | P0 | [Recommendation Strategy v1.0](../docs/sprint3/vuong020304/recommendation_strategy_v1.md) và ma trận persona-to-offer | Customer Profile, Customer Feature Dataset, Customer Segmentation và Customer Score của Sprint 2 | DONE |
| `S3-C360-02` | Sprint 3 | Recommendation Strategy và Rule Engine Design | Cao Đặng Quốc Vương | P0 | [Rule schema](../docs/sprint3/vuong020304/recommendation_rule_schema.md), [YAML rules](../docs/sprint3/vuong020304/recommendation_rules_v1.yaml) và [JSON rules](../docs/sprint3/vuong020304/recommendation_rules_v1.json), đặc tả precedence/fallback | `S3-C360-01`, `S2-DOC-02`, `S2-DOC-03` | DONE |
| `S3-C360-03` | Sprint 3 | Recommendation Strategy và Rule Engine Design | Cao Đặng Quốc Vương | P0 | [Recommendation Rule Review](../docs/sprint3/vuong020304/recommendation_rule_review.md), [contract test](../tests/contract/test_sprint3_recommendation_rule_review.py), bộ kịch bản rule đã review và biên bản quyết định nghiệp vụ | `S3-C360-02`, `S3-DATA-03` | DONE; reviewed and merged into `dev` (commit `cfaec2a`) |
| `S3-INT-01` | Sprint 3 | Recommendation Strategy và Rule Engine Design | Cao Đặng Quốc Vương | P0 | [Customer Intelligence API Contract v1.0](../docs/sprint3/vuong020304/customer_intelligence_api_contract_v1.md), [Biên bản thống nhất Team B - Team C](../docs/sprint3/vuong020304/team_c_api_contract_alignment.md), [OpenAPI mock](../team-c-api-contract/openapi.yaml) | `S3-C360-01`, contract Customer Insight API Sprint 2 | DONE |
| `S3-DATA-01` | Sprint 3 | Recommendation Pipeline và Data Validation | Nguyễn Khánh Toàn | P0 | Rule Loader, validator và Rule Processor | `S3-C360-02` | DONE |
| `S3-DATA-02` | Sprint 3 | Recommendation Pipeline và Data Validation | Nguyễn Khánh Toàn | P0 | Recommendation Pipeline có thể tái lập và Recommendation Dataset | `S3-DATA-01` | DONE |
| `S3-DATA-03` | Sprint 3 | Recommendation Pipeline và Data Validation | Nguyễn Khánh Toàn | P0 | Recommendation Validation Report và fixture kiểm thử | `S3-DATA-02` | DONE |
| `S3-DATA-04` | Sprint 3 | Recommendation Pipeline và Data Validation | Nguyễn Khánh Toàn | P0 | [Bằng chứng reload rule và so sánh output trước/sau](../docs/sprint3/toan/s3_data_04_rule_reload_evidence.md) | `S3-DATA-02`, `S3-C360-03` | DONE |
| `S3-ANL-01` | Sprint 3 | Customer Intelligence API, Dashboard và API Documentation | Nguyễn Tuấn Minh | P0 | Customer Intelligence API v1.0 specification | `S3-INT-01`, `S3-C360-02` | DONE |
| `S3-ANL-02` | Sprint 3 | Customer Intelligence API, Dashboard và API Documentation | Nguyễn Tuấn Minh | P0 | Customer Intelligence API v1.0 chạy được | `S3-ANL-01`, `S3-DATA-02` | DONE |
| `S3-ANL-03` | Sprint 3 | Customer Intelligence API, Dashboard và API Documentation | Nguyễn Tuấn Minh | P0 | Swagger/OpenAPI và API Guide v1.0 | `S3-ANL-02` | DONE |
| `S3-ANL-04` | Sprint 3 | Customer Intelligence API, Dashboard và API Documentation | Nguyễn Tuấn Minh | P0 | Dashboard Customer Intelligence v1.0 | `S3-DATA-02`, `S3-ANL-02` | DONE |
| `S3-INT-02` | Sprint 3 | Tích hợp Team C và phát hành | Cao Đặng Quốc Vương | P0 | [Xác nhận nghiệm thu Team C](../docs/sprint3/vuong020304/s3_int_02_team_c_integration_evidence.md) | `S3-ANL-02`, `S3-ANL-03`, `S3-INT-01`, `S3-DOC-01` | DONE |
| `S3-INT-03` | Sprint 3 | Tích hợp Team C và phát hành | Cao Đặng Quốc Vương | P0 | Release checklist và biên bản xác minh v1.0 | `S3-INT-02`, `S3-ANL-04`, `S3-DOC-01`, `S3-DOC-02`, `S3-DOC-03`, `S3-DOC-04`, `S3-DOC-05`, `S3-DOC-06`, `S3-DOC-07` | BACKLOG |
| `S3-DOC-01` | Sprint 3 | Tích hợp Team C và phát hành | Cao Đặng Quốc Vương | P0 | [Team C Integration Guide v1.0](../docs/sprint3/vuong020304/team_c_integration_guide_v1.md) | `S3-INT-01`, `S3-ANL-03` | DONE |
| `S3-DOC-02` | Sprint 3 | Tích hợp Team C và phát hành | Cao Đặng Quốc Vương | P0 | [Rule Document v1.0](../docs/sprint3/vuong020304/recommendation_rule_document_v1.md); [contract test](../tests/contract/test_sprint3_rule_document.py) | `S3-C360-03`, `S3-DATA-04` | DONE |
| `S3-DOC-03` | Sprint 3 | Tích hợp Team C và phát hành | Cao Đặng Quốc Vương | P0 | [Business Definition v1.0](../docs/sprint3/vuong020304/business_definition_v1.md); [contract test](../tests/contract/test_sprint3_business_definition.py) | `S3-C360-01`, `S3-ANL-01` | DONE |
| `S3-DOC-04` | Sprint 3 | Tích hợp Team C và phát hành | Nguyễn Tuấn Minh | P1 | [README Customer Intelligence Platform v1.0](../README.md) | `S3-ANL-03`, `S3-DOC-01`, `S3-DOC-02`, `S3-DOC-03` | DONE |
| `S3-DOC-05` | Sprint 3 | Tích hợp Team C và phát hành | Nguyễn Khánh Toàn | P0 | [Dockerfile](../Dockerfile), [Docker Compose production](../docker-compose.production.yml), [packaging tests](../tests/ops/test_docker_packaging.py) | `S3-DATA-02`, `S3-ANL-02` | DONE |
| `S3-DOC-06` | Sprint 3 | Tích hợp Team C và phát hành | Nguyễn Tuấn Minh | P1 | Demo Video dài không quá 5 phút | `S3-INT-02`, `S3-ANL-04`, `S3-DOC-05` | BACKLOG |
| `S3-DOC-07` | Sprint 3 | Tích hợp Team C và phát hành | Cao Đặng Quốc Vương | P1 | Product slides | `S3-C360-03`, `S3-INT-02`, `S3-DOC-03` | BACKLOG |
| `S3-INT-04` | Sprint 3 | Tích hợp Team C và phát hành | Lead/Platform Owner; Cao Đặng Quốc Vương | P0 | Authentication service-to-service cho Customer Intelligence API production; OpenAPI, runtime và release gate thống nhất | Quyết định security scheme từ Lead/Platform Owner | BLOCKED |
| `S3-INT-05` | Sprint 3 | Tích hợp Team C và phát hành | Cao Đặng Quốc Vương; Team C Integration Owner | P0 | Chính sách `display_name`: chỉ render qua UI structured, không đưa vào prompt, `ToolResult`, model trace hoặc ticket; quy định redaction/retention | Xác nhận data-flow từ Team C; phê duyệt chính sách dữ liệu | DONE |
| `S3-ANL-07` | Sprint 3 | Customer Intelligence API, Dashboard và API Documentation | Nguyễn Tuấn Minh | P1 | OpenAPI v1 đóng schema bằng `additionalProperties: false` cho envelope, `Meta`, `ApiError` và data object chính, kèm contract tests | `S3-ANL-03` | DONE |
| `S3-INT-06` | Sprint 3 | Tích hợp Team C và phát hành | Lead/Platform Owner; Cao Đặng Quốc Vương | P1 | Operational contract production: SLA/SLO, quota, rate limit, timeout, retry/backoff budget và hành vi `429`/`Retry-After` nếu áp dụng | Quyết định vận hành từ Lead/Platform Owner; `S3-INT-04` | BLOCKED |
| `V2-ANL-01` | API v2 | Customer Intelligence API | Nguyễn Tuấn Minh | P2 | Loại metadata response-level trùng khỏi `data`; giữ `meta` là nguồn canonical và phát hành migration note breaking change | Quyết định API v2; invariant tests của API v1 | BACKLOG |
| `S3-C360-04` | Sprint 3 | Bonus Recommendation Strategy | Cao Đặng Quốc Vương | P2 | Thiết kế thử nghiệm A/B và fixture mô phỏng | Sprint 3 DoD | DEFERRED |
| `S3-DATA-05` | Sprint 3 | Bonus Recommendation Pipeline | Nguyễn Khánh Toàn | P2 | Schema và pipeline mẫu cho Recommendation History | Sprint 3 DoD | DEFERRED |
| `S3-ANL-05` | Sprint 3 | Bonus Analytics | Nguyễn Tuấn Minh | P2 | Báo cáo đánh giá Recommendation mô phỏng | Sprint 3 DoD, `S3-DATA-05` | DEFERRED |
| `S3-ANL-06` | Sprint 3 | Bonus Analytics | Nguyễn Tuấn Minh | P2 | Prototype rule-management UI | Sprint 3 DoD, `S3-C360-02` | DEFERRED |
