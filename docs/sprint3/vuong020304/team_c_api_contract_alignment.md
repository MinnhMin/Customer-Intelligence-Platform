# S3-INT-01: Biên bản thống nhất API với Team C

| Trường | Giá trị |
|---|---|
| **Task** | `S3-INT-01` |
| **Contract** | `customer-intelligence-api-v1.0` |
| **Trạng thái** | `DONE` |
| **Team B phụ trách** | Cao Đặng Quốc Vương |
| **Phạm vi Team C xác nhận** | Chỉ tích hợp `summary` và `recommendation` trong AI Concierge đợt đầu |
| **Ngày xác nhận** | 2026-08-13 |

## 1. Phạm vi đã thống nhất

Team C xác nhận AI Concierge đợt đầu chỉ gọi hai endpoint:

```text
GET /v1/customer/{id}/summary
GET /v1/customer/{id}/recommendation
```

API v1 vẫn công bố thêm endpoint sau cho consumer mở rộng:

```text
GET /v1/customer/{id}/insight
```

Route insight không phải phạm vi tích hợp bắt buộc của Team C trong đợt đầu.

## 2. Quyết định contract của Team B

- Public route dùng prefix `/v1`.
- Response envelope dùng `{data, meta, error}`.
- `summary` trả segment, RFM score, favorite hotel/location, last booking,
  recommendation chính và explanation.
- `recommendation` trả chính xác một item với `rank = 1`, code/title, `rule_id`,
  `rule_version`, evidence và explanation.
- Cùng snapshot dùng cùng `as_of_date`, `data_version` và `rule_version`; `meta`
  là nguồn canonical khi data schema lặp metadata. Lệch metadata không được render
  như response thành công, phải giữ `request_id` để Team B đối soát.
- Runtime data route yêu cầu `X-API-Key` từ `CUSTOMER_INTELLIGENCE_API_KEY`; Prism
  mock có thể không enforce key nhưng collection vẫn gửi header.
- Không dùng Bearer token và không dùng `TEAM_A_API_KEY` của outbound Team B -> Team A.
- Không trả email, phone hoặc ngày sinh đầy đủ.
- Fallback dùng `SYSTEM_FALLBACK`, `NO_ELIGIBLE_RULE_MATCHED`,
  `GENERAL_OFFER` và `Ưu đãi phổ thông`.
- Fixture fallback dùng customer `1002`, trong đó `New Customer` đã được
  segmentation xác nhận theo lifecycle; không suy diễn từ `booking_count = 0`
  riêng lẻ.
- Mã lỗi gồm `INVALID_CUSTOMER_ID`, `CUSTOMER_NOT_FOUND`, `DATA_NOT_READY`,
  `INTERNAL_ERROR`, `API_KEY_INVALID` và `API_AUTH_NOT_CONFIGURED`.
- Timeout runtime bình thường là 5 giây; `--max-time 90` chỉ dùng cho smoke
  test/warm-up demo. Retry tối đa 2 lần cho lỗi kết nối hoặc `502/503/504` khi đó
  là gateway/deployment error ngoài application contract, không phải response do
  OpenAPI v1 khai báo. Không retry `400`, `401`, `404`, `409`, `500` hoặc `503
  API_AUTH_NOT_CONFIGURED`.
- Không log `display_name` trong log, trace hoặc ticket; khi đối soát dùng
  `customer_id`, `request_id`, HTTP status/error code, thời điểm và version.
- `display_name` chỉ được render qua UI structured field. Team C không đưa field
  này vào prompt, `ToolResult`, model trace, log hoặc ticket. Việc redaction và
  retention cho bất kỳ model path nào được phê duyệt trong tương lai cần
  Data/Platform Owner approval.
- `insight` chủ đích phụ thuộc Recommendation Dataset để ba route dùng snapshot
  nhất quán; route này optional và không khả dụng sớm hơn `summary`/`recommendation`.

## 3. Fixture nghiệm thu

Team C dùng các scenario trong `team-c-api-contract/openapi.yaml`:

| Scenario | Mục đích |
|---|---|
| `matched` | Summary/recommendation hợp lệ cho VIP. |
| `churn_risk` | Recommendation giữ chân cho Churn Risk. |
| `fallback` | Hiển thị `SYSTEM_FALLBACK` và explanation fallback. |
| `customer_not_found` | Xử lý HTTP `404`. |
| `data_not_ready` | Xử lý HTTP `409`. |

Bằng chứng tích hợp cần có request/response đã khử dữ liệu nhạy cảm, thời điểm,
customer fixture, `data_version`, `rule_version` và ảnh/kết quả AI Concierge
hiển thị summary hoặc recommendation cùng explanation.

## 4. Điểm mở

Runtime v1 yêu cầu `X-API-Key` trên data route; server đọc
`CUSTOMER_INTELLIGENCE_API_KEY`. `/v1/docs` và `/v1/openapi.json` vẫn public để
discovery hoạt động. Thiếu hoặc sai client key trả `401 API_KEY_INVALID`; server
thiếu hoặc blank key trả `503 API_AUTH_NOT_CONFIGURED`. Đây là boundary của API
Team B phục vụ Team C, không kế thừa cơ chế xác thực Team A. Prism mock có thể
không enforce key để Team C phát triển client offline. `S3-ANL-03` phải giữ
API Guide runtime và canonical OpenAPI đồng bộ.

| Điểm mở | Owner | Hạn xử lý | Trạng thái |
|---|---|---|---|
| Inbound API key cho API v1 | Team B cấu hình `CUSTOMER_INTELLIGENCE_API_KEY`; Team C gửi `X-API-Key` | Đã cập nhật trong canonical OpenAPI, API Guide và Integration Guide | Prism mock có thể không enforce key |
| Bằng chứng AI Concierge hiển thị summary/recommendation | Team C Integration Owner và Cao Đặng Quốc Vương | Trước `S3-INT-02` nghiệm thu integration | Mở, là bằng chứng nghiệm thu |

## Tài liệu liên quan

- [Team C Integration Guide v1.0](team_c_integration_guide_v1.md)
- [API Contract v1.0](customer_intelligence_api_contract_v1.md)
- [OpenAPI mock](../../../team-c-api-contract/openapi.yaml)
- [Team C README](../../../team-c-api-contract/README.md)
- [Team C Context](../../../team-c-api-contract/CONTEXT.md)
