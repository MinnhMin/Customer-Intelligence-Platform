# S3-INT-02 - Checklist nghiệm thu tích hợp Team C

| Thuộc tính | Giá trị |
|---|---|
| **Task** | `S3-INT-02` - Kiểm thử tích hợp Customer Intelligence API với Team C AI Concierge |
| **Owner** | Cao Đặng Quốc Vương phối hợp Team C Integration Owner |
| **Trạng thái** | `DONE` |
| **Phạm vi** | `summary` và `recommendation` trong AI Concierge |
| **Môi trường** | Prism mock cho contract/fallback/lỗi; hosted runtime cho evidence UI cuối |
| **Nguồn chuẩn** | [Integration Guide](team_c_integration_guide_v1.md), [API Contract](customer_intelligence_api_contract_v1.md), [OpenAPI](../../../team-c-api-contract/openapi.yaml) |

## 1. Mục tiêu nghiệm thu

Chứng minh Team C gọi được Customer Intelligence API từ AI Concierge, hiển thị
summary hoặc recommendation cùng explanation cho người dùng, và xử lý contract
v1 đúng quy định. Prism mock xác nhận đủ scenario contract; hosted runtime xác
nhận luồng API thật và UI cuối.

## 2. Thông tin phiên nghiệm thu

Điền một dòng cho mỗi lần chạy có evidence:

| Thời điểm UTC | Người thực hiện | AI Concierge commit/PR | Môi trường | Base URL | Customer fixture | `data_version` | `rule_version` | Kết quả |
|---|---|---|---|---|---|---|---|---|
| | | | | | | | | |

### Phản hồi Team C ngày 2026-08-21

Team C xác nhận đã review contract `v1.0.0`, cập nhật guide, và client hiện tương
thích mà không cần sửa code. Họ cũng xác nhận tuân thủ timeout/retry và boundary
`display_name`. Contract test hiện tại xác nhận schema đóng và các guide khớp
contract (`29 passed`).

Owner chấp nhận xác nhận này làm nghiệm thu `S3-INT-02` và chuyển task sang
`DONE`. Team C không cần nộp thêm request/response, ảnh UI hoặc kết quả từng case.
Các checklist bên dưới được giữ làm tham chiếu cho lần tích hợp sau, không phải
điều kiện mở của task đã đóng.

## 3. Preflight

- [ ] Team C đã đọc Integration Guide và API Contract.
- [ ] Prism chạy tại `http://localhost:4010`.
- [ ] Hosted runtime mở được `/v1/docs` và `/v1/openapi.json`.
- [ ] AI Concierge cấu hình timeout `5 giây`.
- [ ] Không gửi API key hoặc Bearer token cho mock/demo hiện tại.
- [ ] Client chỉ retry lỗi kết nối hoặc `502/503/504`, tối đa hai lần.
- [ ] Client không retry `400`, `404`, `409`, `500`.
- [ ] `display_name` chỉ render trong UI structured field; không đưa vào prompt,
  `ToolResult`, model trace, log hoặc ticket.

## 4. Kiểm thử Prism mock

Mỗi case lưu request/response đã khử định danh, HTTP status, `request_id`, thời
điểm và ảnh/kết quả AI Concierge. Không lưu `display_name` trong evidence.

| ID | Scenario và request | Tiêu chí đạt | Evidence cần lưu | Đạt |
|---|---|---|---|---|
| P1 | `GET /v1/customer/1001/summary` với `Prefer: example=matched` | HTTP `200`; UI hiển thị segment, recommendation chính và explanation. | Request/response redacted; ảnh UI. | [ ] |
| P2 | `GET /v1/customer/1001/recommendation` với `Prefer: example=matched` | HTTP `200`; đúng một item `rank = 1`, có title, `rule_id`, `rule_version`, evidence và explanation. | Request/response redacted; ảnh UI. | [ ] |
| P3 | `GET /v1/customer/1004/recommendation` với `Prefer: example=churn_risk` | HTTP `200`; UI hiển thị Win-back Offer và explanation. | Request/response redacted; ảnh UI. | [ ] |
| P4 | `GET /v1/customer/1002/recommendation` với `Prefer: example=fallback` | HTTP `200`; `rule_id = SYSTEM_FALLBACK`, `code = GENERAL_OFFER`, `evidence.outcome = NO_ELIGIBLE_RULE_MATCHED`; UI vẫn hiển thị explanation, không coi là lỗi. | Request/response redacted; ảnh UI. | [ ] |
| P5 | `GET /v1/customer/abc/summary` với `Prefer: code=400, example=invalid_customer_id` | HTTP `400`, `error.code = INVALID_CUSTOMER_ID`; UI hướng dẫn request không hợp lệ; không retry. | Response redacted; ảnh UI hoặc log redacted. | [ ] |
| P6 | `GET /v1/customer/9999/summary` với `Prefer: code=404, example=customer_not_found` | HTTP `404`, `error.code = CUSTOMER_NOT_FOUND`; UI báo không có dữ liệu customer; không retry. | Response redacted; ảnh UI hoặc log redacted. | [ ] |
| P7 | `GET /v1/customer/1001/summary` với `Prefer: code=409, example=data_not_ready` | HTTP `409`, `error.code = DATA_NOT_READY`; UI báo unavailable, không render recommendation/fallback, không retry. | Response redacted; ảnh UI hoặc log redacted. | [ ] |
| P8 | `GET /v1/customer/1001/summary` với `Prefer: code=500, example=internal_error` | HTTP `500`, `error.code = INTERNAL_ERROR`; UI báo lỗi dịch vụ, giữ `request_id` để đối soát, không retry. | Response redacted; ảnh UI hoặc log redacted. | [ ] |

## 5. Kiểm thử hosted runtime

Customer fixture hosted hiện là `1`. Nếu runtime thay fixture, ghi customer ID
thực dùng vào bảng phiên nghiệm thu và không đưa dữ liệu định danh vào evidence.

| ID | Request | Tiêu chí đạt | Evidence cần lưu | Đạt |
|---|---|---|---|---|
| H1 | `GET /v1/customer/1/summary` | HTTP `200`; envelope `{data, meta, error}` hợp lệ; AI Concierge hiển thị summary cùng explanation. | Request/response redacted; thời điểm; `request_id`; `as_of_date`; `data_version`; `rule_version`; ảnh UI. | [ ] |
| H2 | `GET /v1/customer/1/recommendation` | HTTP `200`; AI Concierge hiển thị recommendation cùng explanation và `rank = 1`. | Request/response redacted; thời điểm; `request_id`; `as_of_date`; `data_version`; `rule_version`; ảnh UI. | [ ] |

Khi render response thành công, AI Concierge phải đọc `meta.as_of_date`,
`meta.data_version` và `meta.rule_version` từ response, không hard-code.

## 6. Log issue và retest

Ghi mọi lỗi contract, mapping hoặc UI; một case từng lỗi chỉ được đánh dấu đạt
sau khi retest thành công.

| ID case | Lỗi phát hiện | Owner | Link issue/PR | Thời điểm retest | Kết quả retest |
|---|---|---|---|---|---|
| | | | | | |

## 7. Quyết định đóng task

- [x] Team C xác nhận tích hợp AI Concierge tương thích với contract v1.0.0.
- [x] Team C xác nhận tuân thủ timeout/retry và boundary `display_name`.
- [x] Team C không yêu cầu thay đổi contract hoặc cải thiện thêm.
- [x] Owner chấp nhận phản hồi ngày `2026-08-21` làm nghiệm thu `S3-INT-02`.

| Người xác nhận Team C | Ngày xác nhận | Link evidence/PR | Kết luận |
|---|---|---|---|
| | | | |
