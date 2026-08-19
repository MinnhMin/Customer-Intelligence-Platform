# S3-INT-01: Biên bản thống nhất API với Team C

| Trường | Giá trị |
|---|---|
| **Task** | `S3-INT-01` |
| **Contract** | `customer-intelligence-api-v1.0` |
| **Trạng thái** | `REVIEW` |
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
- `recommendation` trả `rank`, code/title, `rule_id`, `rule_version`, evidence
  và explanation.
- Cùng snapshot dùng cùng `as_of_date`, `data_version` và `rule_version`.
- Mock không authentication và không yêu cầu API key hoặc Bearer token.
- Không trả email, phone hoặc ngày sinh đầy đủ.
- Fallback dùng `SYSTEM_FALLBACK`, `NO_ELIGIBLE_RULE_MATCHED`,
  `GENERAL_OFFER` và `Ưu đãi phổ thông`.
- Fixture fallback dùng customer `1002`, trong đó `New Customer` đã được
  segmentation xác nhận theo lifecycle; không suy diễn từ `booking_count = 0`
  riêng lẻ.
- Mã lỗi gồm `INVALID_CUSTOMER_ID`, `CUSTOMER_NOT_FOUND`, `DATA_NOT_READY` và
  `INTERNAL_ERROR`.
- Timeout đề xuất là 5 giây; retry tối đa 2 lần cho lỗi kết nối hoặc
  `502/503/504`; không retry `400`, `404`, `409`.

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

Authentication chưa bật trên Prism mock và trên demo runtime v1. Security scheme
cho production do Lead/Platform Owner của Customer Intelligence Platform quyết
định: đây là boundary của API Team B phục vụ Team C, không kế thừa cơ chế xác
thực mà Team A áp cho API dữ liệu inbound. Sau khi có quyết định, Team B cập nhật
security scheme trong OpenAPI, API Guide và Integration Guide. Điểm mở này không
chặn route, response, fixture hoặc việc Team C phát triển client mock.

`S3-ANL-03` phát hành Swagger v1 và API Guide runtime ở trạng thái không auth,
không chờ điểm mở này đóng. Khi Lead/Platform Owner chốt security scheme, contract
canonical được cập nhật trước và Swagger tự khớp theo, vì `/v1/openapi.json` phục
vụ đúng nội dung file canonical.

| Điểm mở | Owner | Hạn xử lý | Trạng thái |
|---|---|---|---|
| Security scheme production cho API v1 | Lead/Platform Owner quyết định; Team B cập nhật tài liệu sau quyết định | Chờ Lead/Team C xác nhận trong review record | Mở, không chặn mock/API v1 không auth |
| Bằng chứng AI Concierge hiển thị summary/recommendation | Team C Integration Owner và Cao Đặng Quốc Vương | Trước `S3-INT-02` nghiệm thu integration | Mở, là bằng chứng nghiệm thu |

## Tài liệu liên quan

- [Team C Integration Guide v1.0](team_c_integration_guide_v1.md)
- [API Contract v1.0](customer_intelligence_api_contract_v1.md)
- [OpenAPI mock](../../../team-c-api-contract/openapi.yaml)
- [Team C README](../../../team-c-api-contract/README.md)
- [Team C Context](../../../team-c-api-contract/CONTEXT.md)
