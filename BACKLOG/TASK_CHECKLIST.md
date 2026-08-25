# Checklist Task Customer Intelligence Platform

Checklist này dùng để tick tiến độ nhanh cho 64 task của ba Sprint. Đây không phải nguồn thay thế cho Product Backlog hoặc tiêu chí nghiệm thu chi tiết trong các tài liệu Sprint.

Ô checkbox chỉ được tick khi task đạt `DONE` theo [Định nghĩa Hoàn thành](README.md). Task đang ở trạng thái trung gian được ghi chú bằng **Trạng thái:** ngay trên dòng của task.

## Tài liệu nguồn

- [README Backlog](README.md)
- [Product Backlog](PRODUCT_BACKLOG.md)
- [Sprint 1 - Customer 360 Foundation](SPRINT_1_CUSTOMER_360_FOUNDATION.md)
- [Sprint 2 - Customer Segmentation & Insight Engine](SPRINT_2_SEGMENTATION_INSIGHT.md)
- [Sprint 3 - Recommendation & Customer Intelligence API](SPRINT_3_RECOMMENDATION_API.md)

## Sprint 1 - Customer 360 Foundation

### Customer 360

- [x] `S1-C360-01` Phân tích API và Data Dictionary của Team A — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** API contract của Team A, `GET /customers`, `GET /bookings`, Hotel API và Data Dictionary — **Trạng thái:** `DONE`, bàn giao [Team A Contract và Data Dictionary](../docs/sprint1/vuong020304/team_a_contract_data_dictionary.md)
- [x] `S1-C360-02` Thiết kế model Customer 360 và Customer Profile — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S1-C360-01` — **Trạng thái:** `DONE`, bàn giao [Customer 360 Model](../docs/sprint1/vuong020304/customer_360_model.md)
- [x] `S1-C360-03` Định nghĩa rule identity và Customer Profile — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S1-C360-01`, `S1-C360-02` — **Trạng thái:** `DONE`, bàn giao [Identity Business Rules](../docs/sprint1/vuong020304/identity_business_rules.md)
- [x] `S1-C360-04` Review contract Customer Model và Feature Dataset — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S1-C360-02`, `S1-ANL-02` — **Trạng thái:** `DONE`, bàn giao [Customer Model và Feature Contract Review](../docs/sprint1/vuong020304/customer_model_feature_contract_review.md)

### Analytics

- [x] `S1-ANL-01` Định nghĩa KPI và Business Metrics — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** `S1-C360-01`
- [x] `S1-ANL-02` Đặc tả Customer Feature Dataset và công thức — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** `S1-C360-02`, `S1-ANL-01` — **Trạng thái:** `DONE`, Lead đã duyệt [Customer Feature Dataset Contract](../docs/sprint1/minh/feature_dataset_contract.md)
- [x] `S1-ANL-03` Kiểm tra metrics bằng customer đại diện — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** `S1-ANL-01`, `S1-ANL-02`, `S1-DATA-04` — **Trạng thái:** `DONE`, bằng chứng: [Nhật ký kiểm tra metric](../docs/sprint1/minh/metric_verification_log.md)

### Kỹ thuật dữ liệu

- [x] `S1-DATA-01` Xây dựng tích hợp API Team A — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S1-C360-01` — **Trạng thái:** `DONE`, bằng chứng tái lập tại `tests/integration/test_sprint1_pipeline.py::test_sprint1_pipeline_is_reproducible_for_same_input`, manifest ghi `base_url`/`fetched_at`/`snapshot_checksums`
- [x] `S1-DATA-02` Làm sạch và chuẩn hóa Customer Dataset — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S1-DATA-01`, `S1-C360-03` — **Trạng thái:** `DONE`, bằng chứng tại `tests/unit/test_identity_resolution.py` và `tests/unit/test_team_a_client.py`
- [x] `S1-DATA-03` Kiểm tra booking thiếu và tham chiếu — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S1-DATA-01`, `S1-DATA-02` — **Trạng thái:** `DONE`, bằng chứng tại `tests/unit/test_referential_checks.py`
- [x] `S1-DATA-04` Sinh Customer Dataset và Feature Dataset — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S1-C360-04`, `S1-ANL-02`, `S1-DATA-02`, `S1-DATA-03` — **Trạng thái:** `DONE`, bằng chứng tại `tests/unit/test_customer360.py`, `tests/unit/test_transaction_checks.py`; manifest ghi checksum đầu ra (`customer_dataset`, `customer_feature_dataset`)
- [x] `S1-DATA-05` Phát hành Data Quality Report — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S1-DATA-02`, `S1-DATA-03`, `S1-DATA-04` — **Trạng thái:** `DONE`, bằng chứng: `data_quality_report.json` (`status="COMPLETE"`) sinh bởi `pipelines/sprint1.py`, đối chiếu đủ 9 mục Data Quality Checklist

### Tích hợp và tài liệu

- [x] `S1-INT-01` Kiểm tra luồng đầu-cuối Customer 360 — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S1-DATA-04`, `S1-DATA-05`, `S1-DOC-01` — **Trạng thái:** `DONE`, bằng chứng: [Sprint 1 Integration Evidence](../docs/sprint1/vuong020304/sprint1_integration_evidence.md)
- [x] `S1-DOC-01` Viết Customer Dictionary và Business Definition — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S1-C360-03`, `S1-ANL-02`, `S1-DATA-04` — **Trạng thái:** `DONE`, bàn giao [Customer Dictionary](../docs/customer_dictionary.md) và [Metric Definitions](../docs/metric_definitions.md)
- [x] `S1-DOC-02` Viết README bàn giao Sprint 2 — **Owner:** Cao Đặng Quốc Vương — **Priority:** P1 — **Phụ thuộc:** `S1-DATA-05`, `S1-DOC-01` — **Trạng thái:** `DONE`, bàn giao: [README Sprint 2 Handoff](../README.md)

### Bonus Challenge

Các task sau không tính vào Sprint Goal bắt buộc; task chưa triển khai giữ `P2 / DEFERRED`.

- [x] `S1-ANL-04` Đặc tả thử nghiệm feature RFM — **Owner:** Nguyễn Tuấn Minh — **Priority:** P2 — **Phụ thuộc:** Sprint 1 DoD — **Trạng thái:** `DONE`, bàn giao: [Đặc tả Kỹ thuật RFM Features](../docs/sprint1/minh/rfm_feature_specification.md) và [Phân bố điểm RFM](../docs/sprint1/minh/rfm_distribution_summary.md)
- [x] `S1-ANL-05` Định nghĩa thử nghiệm Customer Score — **Owner:** Nguyễn Tuấn Minh — **Priority:** P2 — **Phụ thuộc:** `S1-ANL-04`, Sprint 1 DoD — **Trạng thái:** `DONE`, bàn giao: [Định nghĩa Customer Score Thử nghiệm](../docs/sprint1/minh/customer_score_definition.md)
- [ ] `S1-DATA-06` Tạo fixture 10.000 customer có seed — **Owner:** Nguyễn Khánh Toàn — **Priority:** P2 / DEFERRED — **Phụ thuộc:** Sprint 1 DoD
- [ ] `S1-DOC-03` Tài liệu ánh xạ Semantic Layer — **Owner:** Cao Đặng Quốc Vương — **Priority:** P2 / DEFERRED — **Phụ thuộc:** `S1-DOC-01`, Sprint 1 DoD

## Sprint 2 - Customer Segmentation & Insight Engine

### Customer Segmentation

- [x] `S2-C360-01` Định nghĩa Segmentation Framework và precedence — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** Customer Profile, Customer Feature Dataset, Business Metrics và Data Quality Report của Sprint 1 — **Trạng thái:** `DONE`, bàn giao [Segmentation Framework](../docs/sprint2/vuong020304/segmentation_framework.md)
- [x] `S2-C360-02` Tài liệu hóa rule sáu segment — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S2-C360-01` — **Trạng thái:** `DONE`, approved draft: [Segmentation Rule Definition](../docs/sprint2/vuong020304/segmentation_rule_definition.md)
- [x] `S2-C360-03` Triển khai logic rule-based segmentation — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S2-C360-01`, `S2-C360-02`, `S2-DATA-01` — **Trạng thái:** `DONE`, test liên quan: `56 passed`.
- [x] `S2-C360-04` Kiểm tra khả năng giải thích segment — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S2-C360-03`, `S2-DATA-03` — **Trạng thái:** `DONE`, artifact: [Segmentation Scenario Validation](../docs/sprint2/vuong020304/segmentation_scenario_validation.md) (`SC-01` through `SC-08`, all `PASS`); test: `python -B -m pytest -p no:cacheprovider tests/contract/test_sprint2_segmentation_scenarios.py` (`1 passed`).

### Scoring Pipeline và Data Validation

- [x] `S2-DATA-01` Thực hiện pre-validation dữ liệu — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** Customer Feature Dataset, Business Metrics và Data Quality Report của Sprint 1; `S2-C360-01` — **Trạng thái:** `DONE`
- [x] `S2-DATA-02` Xây dựng scoring pipeline RFM-only tái lập — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S2-DATA-01`, `S2-DOC-03` — **Trạng thái:** `DONE`
- [x] `S2-DATA-03` Sinh và kiểm tra Customer Score Dataset — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S2-C360-03`, `S2-DATA-02` — **Trạng thái:** `DONE`
- [x] `S2-DATA-04` Phát hành Validation Report Sprint 2 — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S2-DATA-01`, `S2-DATA-03`, `S2-ANL-04` — **Trạng thái:** `DONE`, artifact: `sprint2_validation_report.json` sinh bởi `pipelines/sprint2.py::run_sprint2_validation_report` (`quality/validation_report.py`); gom count+example theo issue group (kế thừa `summarize_audit_events` từ S1-DATA-05), xác nhận phân bố sáu segment, phạm vi score, đối soát input/eligible partition độc lập, checksum tái lập, và gấp kết quả `reconciliation_report.json` (S2-ANL-04) khi có; test: `pytest tests/unit/test_validation_report.py tests/integration/test_sprint2_validation_report.py` (15 passed).

### Insight API, Analytics và Dashboard

- [x] `S2-ANL-01` Đặc tả Customer Insight API — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** Customer Profile; `S2-C360-01`, `S2-DOC-03` — **Trạng thái:** `DONE`, approved draft: [Customer Insight API Specification](../docs/sprint2/minh/customer_insight_api_spec.md)
- [x] `S2-ANL-02` Triển khai Customer Insight API — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** `S2-ANL-01`, `S2-DATA-03` — **Trạng thái:** `DONE`
- [x] `S2-ANL-03` Xây Dashboard đơn giản — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** `S2-DATA-03` — **Trạng thái:** `DONE`
- [x] `S2-ANL-04` Đối soát API, Dashboard và dataset — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** `S2-ANL-02`, `S2-ANL-03` — **Trạng thái:** `DONE`

### Tích hợp và tài liệu

- [x] `S2-INT-01` Tích hợp luồng Segment/Score đến API/Dashboard — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S2-C360-04`, `S2-DATA-04`, `S2-ANL-04`, `S2-DOC-01`, `S2-DOC-02`, `S2-DOC-03` — **Trạng thái:** `DONE`, evidence: [Sprint 2 Integration Evidence](../docs/sprint2/vuong020304/sprint2_integration_evidence.md)
- [x] `S2-DOC-01` Viết API Usage và Dashboard Guide — **Owner:** Nguyễn Tuấn Minh — **Priority:** P1 — **Phụ thuộc:** `S2-ANL-01`, `S2-ANL-02`, `S2-ANL-03` — **Trạng thái:** `DONE`, artifacts: [API Usage](../docs/sprint2/minh/api_usage.md), [Dashboard Guide](../docs/sprint2/minh/dashboard_guide.md)
- [x] `S2-DOC-02` Viết Rule Definition segmentation — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S2-C360-02`, `S2-C360-04` — **Trạng thái:** `DONE`
- [x] `S2-DOC-03` Viết Score Formula RFM-only và ghi nhận Engagement deferred — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** Business Metrics của Sprint 1, `S2-C360-01` — **Trạng thái:** `DONE`, approved draft: [Score Formula](../docs/sprint2/minh/score_formula.md)

### Bonus Challenge

Các task sau không tính vào Sprint Goal bắt buộc; task chưa triển khai giữ `P2 / DEFERRED`.

- [x] `S2-ANL-05` So sánh thử nghiệm K-Means — **Owner:** Nguyễn Tuấn Minh — **Priority:** P2 — **Phụ thuộc:** Sprint 2 DoD — **Trạng thái:** `DONE`, artifact: [K-Means Experiment](../docs/sprint2/minh/kmeans_experiment.md)
- [x] `S2-C360-05` Xây dựng persona thử nghiệm — **Owner:** Cao Đặng Quốc Vương — **Priority:** P2 — **Phụ thuộc:** Sprint 2 DoD — **Trạng thái:** `DONE`, artifact: [Customer Persona Experiment](../docs/sprint2/vuong020304/customer_persona_experiment.md)
- [x] `S2-ANL-06` Tính CLV đơn giản thử nghiệm — **Owner:** Nguyễn Tuấn Minh — **Priority:** P2 — **Phụ thuộc:** Sprint 2 DoD — **Trạng thái:** `DONE`, artifact: [CLV Experiment](../docs/sprint2/minh/clv_experiment.md)
- [x] `S2-C360-06` Thử nghiệm Rule Engine JSON-only — **Owner:** Cao Đặng Quốc Vương — **Priority:** P2 — **Phụ thuộc:** Sprint 2 DoD, `S2-DOC-02` — **Trạng thái:** `DONE`, artifact: [Rule Engine Experiment](../docs/sprint2/vuong020304/rule_engine_experiment.md) và [JSON config](../docs/sprint2/vuong020304/segmentation_rules_experiment.json)

## Sprint 3 - Recommendation & Customer Intelligence API

### Recommendation Strategy và Rule Engine Design

- [x] `S3-C360-01` Định nghĩa Recommendation Strategy rule-based — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** Customer Profile, Customer Feature Dataset, Customer Segmentation và Customer Score của Sprint 2 — **Trạng thái:** `DONE`, đã review và merge vào `dev` (commit `9a38cfe`), artifact: [Recommendation Strategy v1.0](../docs/sprint3/vuong020304/recommendation_strategy_v1.md)
- [x] `S3-C360-02` Định nghĩa schema rule YAML/JSON và precedence — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S3-C360-01`, `S2-DOC-02`, `S2-DOC-03` — **Trạng thái:** `DONE`, artifacts: [Rule schema](../docs/sprint3/vuong020304/recommendation_rule_schema.md), [YAML rules](../docs/sprint3/vuong020304/recommendation_rules_v1.yaml), [JSON rules](../docs/sprint3/vuong020304/recommendation_rules_v1.json)
- [x] `S3-C360-03` Review và kiểm thử Business Rule — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S3-C360-02`, `S3-DATA-03` — **Trạng thái:** `DONE`, đã review và merge vào `dev` (commit `cfaec2a`), artifact: [Recommendation Rule Review](../docs/sprint3/vuong020304/recommendation_rule_review.md), contract test: [test_sprint3_recommendation_rule_review.py](../tests/contract/test_sprint3_recommendation_rule_review.py); focused verification: `pytest tests/contract/test_sprint3_recommendation_rule_review.py -q`; full acceptance evidence: RR-01 đến RR-10, năm production rule, New Customer exclusion/fallback, missing-feature trace, precedence/tie-break, malformed/duplicate/operator/undefined-field/persona-partition/template/reload rejection và published-artifact validation, được ghi trong review artifact tại các mục `Bằng chứng tự động` và `Supplemental evidence for RR-07 and RR-10`.
- [x] `S3-INT-01` Thống nhất API contract với Team C — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S3-C360-01`, contract Customer Insight API Sprint 2 — **Trạng thái:** `DONE`, artifacts: [Customer Intelligence API Contract v1.0](../docs/sprint3/vuong020304/customer_intelligence_api_contract_v1.md), [Biên bản Team B - Team C](../docs/sprint3/vuong020304/team_c_api_contract_alignment.md), OpenAPI mock; Prism contract regression tại `tests/contract/test_team_c_mock_contract.py`, commit `ac94a91`

### Recommendation Pipeline và Data Validation

- [x] `S3-DATA-01` Triển khai YAML/JSON Rule Processor — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S3-C360-02` — **Trạng thái:** `DONE`, implementation: `recommendations/rules.py`; YAML/JSON equivalence, validation, precedence, missing-feature, fallback, atomic activation và rollback được kiểm thử tại `tests/unit/test_recommendation_rules.py`
- [x] `S3-DATA-02` Xây Recommendation Pipeline và Dataset — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S3-DATA-01` — **Trạng thái:** `DONE`, implementation: `pipelines/sprint3.py::run_sprint3_recommendations` và `datasets/recommendation_dataset.py`; integration/reproducibility evidence tại `tests/integration/test_sprint3_recommendations.py`
- [x] `S3-DATA-03` Kiểm tra coverage, rule lỗi và output — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S3-DATA-02` — **Trạng thái:** `DONE`, artifact: `recommendation_validation_report.json` sinh bởi `pipelines/sprint3.py::run_sprint3_validation_report` (`quality/recommendation_validation_report.py`); rule/fallback coverage theo % trên toàn bộ rule kể cả rule 0 match, breakdown `supported_personas`/`excluded_personas`, phát hiện metadata thiếu, bản ghi trùng, fallback sai shape, rule gán sai persona/bị disable, cộng dồn quarantine từ S3-DATA-02; test: `pytest tests/unit/test_recommendation_validation_report.py tests/integration/test_sprint3_validation_report.py` (15 passed).
- [x] `S3-DATA-04` Chứng minh reload rule không sửa source — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S3-DATA-02`, `S3-C360-03` — **Trạng thái:** `DONE`, artifact: [Rule Reload Evidence](../docs/sprint3/toan/s3_data_04_rule_reload_evidence.md); acceptance/regression tests: `145 passed`

### Customer Intelligence API, Dashboard và API Documentation

- [x] `S3-ANL-01` Đặc tả endpoint summary, insight, recommendation — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** `S3-INT-01`, `S3-C360-02` — **Trạng thái:** `DONE`, canonical contract: [openapi.yaml](../team-c-api-contract/openapi.yaml); contract/API verification: `tests/contract/test_sprint3_customer_intelligence_api_v1.py`, `tests/contract/test_sprint3_openapi_publication.py`, `tests/api/test_v1_customer_intelligence.py`
- [x] `S3-ANL-02` Triển khai API và Error Handling — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** `S3-ANL-01`, `S3-DATA-02` — **Trạng thái:** `DONE`, source routes v1, Render artifact build và hosted smoke test đã xác minh ba route với fixture `1`, cùng error `400` cho ID invalid
- [x] `S3-ANL-03` Phát hành Swagger và API Guide — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** `S3-ANL-02` — **Trạng thái:** `DONE`, guide và canonical `/v1/docs`/`/v1/openapi.json` đã được kiểm tra hosted với status `200`
- [x] `S3-ANL-04` Hoàn thiện Dashboard với recommendation — **Owner:** Nguyễn Tuấn Minh — **Priority:** P0 — **Phụ thuộc:** `S3-DATA-02`, `S3-ANL-02` — **Trạng thái:** `DONE`; Dashboard, đối soát Recommendation Dataset/API/Dashboard và regression tests đã xác minh (`983 passed`).

### Tích hợp Team C và phát hành

- [x] `S3-INT-02` Kiểm thử tích hợp API với Team C — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S3-ANL-02`, `S3-ANL-03`, `S3-INT-01`, `S3-DOC-01` — **Trạng thái:** `DONE` theo xác nhận Team C ngày `2026-08-21`; artifact: [xác nhận nghiệm thu](../docs/sprint3/vuong020304/s3_int_02_team_c_integration_evidence.md)
- [ ] `S3-INT-03` Xác minh phát hành v1.0 đầu-cuối — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S3-INT-02`, `S3-ANL-04`, `S3-DOC-01`, `S3-DOC-02`, `S3-DOC-03`, `S3-DOC-04`, `S3-DOC-05`, `S3-DOC-06`, `S3-DOC-07`
- [x] `S3-DOC-01` Viết Integration Guide cho Team C — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S3-INT-01`, `S3-ANL-03` — **Trạng thái:** `DONE` theo chỉ đạo owner; artifact: [Team C Integration Guide v1.0](../docs/sprint3/vuong020304/team_c_integration_guide_v1.md); contract test: [test_sprint3_team_c_integration_guide.py](../tests/contract/test_sprint3_team_c_integration_guide.py) (`15 passed`); Team C vẫn nộp bằng chứng AI Concierge tại `S3-INT-02`
- [x] `S3-DOC-02` Phát hành Rule Document — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S3-C360-03`, `S3-DATA-04` — **Trạng thái:** `DONE`, artifact: [Rule Document v1.0](../docs/sprint3/vuong020304/recommendation_rule_document_v1.md); contract test: [test_sprint3_rule_document.py](../tests/contract/test_sprint3_rule_document.py) (`8 passed`)
- [x] `S3-DOC-03` Phát hành Business Definition — **Owner:** Cao Đặng Quốc Vương — **Priority:** P0 — **Phụ thuộc:** `S3-C360-01`, `S3-ANL-01` — **Trạng thái:** `DONE`, artifact: [Business Definition v1.0](../docs/sprint3/vuong020304/business_definition_v1.md); contract test: [test_sprint3_business_definition.py](../tests/contract/test_sprint3_business_definition.py) (`4 passed`)
- [x] `S3-DOC-04` Hoàn thiện README phát hành — **Owner:** Nguyễn Tuấn Minh — **Priority:** P1 — **Phụ thuộc:** `S3-ANL-03`, `S3-DOC-01`, `S3-DOC-02`, `S3-DOC-03` — **Trạng thái:** `DONE`, README đã mô tả kiến trúc, cấu hình, chạy local/Docker, rules, API/Dashboard, smoke test, xử lý lỗi và liên kết tài liệu bàn giao.
- [x] `S3-DOC-05` Đóng gói nền tảng bằng Docker — **Owner:** Nguyễn Khánh Toàn — **Priority:** P0 — **Phụ thuộc:** `S3-DATA-02`, `S3-ANL-02` — **Trạng thái:** `DONE`, bằng chứng: [`Dockerfile`](../Dockerfile), [`docker-compose.production.yml`](../docker-compose.production.yml), [packaging tests](../tests/ops/test_docker_packaging.py) và runbook deploy production.
- [ ] `S3-DOC-06` Sản xuất Demo Video 5 phút — **Owner:** Nguyễn Tuấn Minh — **Priority:** P1 — **Phụ thuộc:** `S3-INT-02`, `S3-ANL-04`, `S3-DOC-05`
- [ ] `S3-DOC-07` Hoàn thiện product slides — **Owner:** Cao Đặng Quốc Vương — **Priority:** P1 — **Phụ thuộc:** `S3-C360-03`, `S3-INT-02`, `S3-DOC-03`

### Bonus Challenge đã hoãn

Các task sau không tính vào Sprint Goal bắt buộc và giữ `P2 / DEFERRED`.

- [ ] `S3-C360-04` Thử nghiệm A/B Recommendation Strategy — **Owner:** Cao Đặng Quốc Vương — **Priority:** P2 / DEFERRED — **Phụ thuộc:** Sprint 3 DoD
- [ ] `S3-DATA-05` Thử nghiệm Recommendation History — **Owner:** Nguyễn Khánh Toàn — **Priority:** P2 / DEFERRED — **Phụ thuộc:** Sprint 3 DoD
- [ ] `S3-ANL-05` Đánh giá Recommendation trên dữ liệu giả lập — **Owner:** Nguyễn Tuấn Minh — **Priority:** P2 / DEFERRED — **Phụ thuộc:** Sprint 3 DoD, `S3-DATA-05`
- [ ] `S3-ANL-06` Xây prototype giao diện quản trị Rule Engine — **Owner:** Nguyễn Tuấn Minh — **Priority:** P2 / DEFERRED — **Phụ thuộc:** Sprint 3 DoD, `S3-C360-02`
