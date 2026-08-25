# S3-INT-01: Customer Intelligence API Contract v1.0

| Trường | Giá trị |
|---|---|
| **Task** | `S3-INT-01` - Thống nhất Customer Intelligence API contract với Team C |
| **Owner** | Cao Đặng Quốc Vương |
| **Priority** | P0 |
| **Trạng thái** | `REVIEW` |
| **Phiên bản contract** | `customer-intelligence-api-v1.0` |
| **Phụ thuộc** | `S3-C360-01`, `S3-C360-02`, Customer Insight API Sprint 2 |
| **Phạm vi Team C xác nhận** | AI Concierge tích hợp `summary` và `recommendation`; `insight` là route v1 mở rộng |
| **Authentication** | Runtime yêu cầu `X-API-Key`; server đọc `CUSTOMER_INTELLIGENCE_API_KEY` |

## 1. Quyết định contract

- API public sử dụng prefix `/v1`.
- API v1 công bố ba route: `summary`, `insight` và `recommendation`.
- Team C chỉ tích hợp `summary` và `recommendation` trong đợt đầu.
- Mọi response dùng envelope `{data, meta, error}`.
- Runtime data route yêu cầu `X-API-Key`; Prism mock có thể không enforce key nhưng
  collection vẫn gửi header để giữ contract parity.
- Không trả email, phone hoặc ngày sinh đầy đủ.
- Cùng customer snapshot phải dùng cùng `as_of_date`, `data_version` và
  `rule_version`.

## 2. Endpoint contract

| Route | Consumer | Nội dung chính |
|---|---|---|
| `GET /v1/customer/{id}/summary` | Team C AI Concierge | Profile rút gọn (`display_name`), segment, RFM score, favorite hotel/location, last booking, recommendation chính và explanation. |
| `GET /v1/customer/{id}/insight` | Consumer mở rộng | Profile, feature, segment, RFM score, formula/data/rule version và as-of date. |
| `GET /v1/customer/{id}/recommendation` | Team C AI Concierge | Recommendation theo rank, code/title, `rule_id`, `rule_version`, evidence và explanation. |

`id` là số nguyên dương và là canonical `customer_id`. ID sai trả `400`; ID
đúng định dạng nhưng không tồn tại trả `404`.

## 3. Response và lỗi

Success:

```json
{
  "data": {},
  "meta": {
    "as_of_date": "2026-07-23",
      "data_version": "sprint1",
      "rule_version": "1.0",
    "request_id": "req-example"
  },
  "error": null
}
```

Error có `data = null`, `meta` và `error` gồm `code`, `message`, `request_id` và
`customer_id` nếu xác định được.

| HTTP | Code | Ý nghĩa |
|---:|---|---|
| `400` | `INVALID_CUSTOMER_ID` | ID không khớp pattern `^[1-9][0-9]*$`. |
| `404` | `CUSTOMER_NOT_FOUND` | Customer không tồn tại trong snapshot. |
| `409` | `DATA_NOT_READY` | Snapshot, score dataset hoặc ruleset chưa sẵn sàng. |
| `500` | `INTERNAL_ERROR` | Lỗi service ngoài dự kiến. |
| `401` | `API_KEY_INVALID` | Header `X-API-Key` thiếu hoặc không khớp. |
| `503` | `API_AUTH_NOT_CONFIGURED` | Runtime chưa cấu hình inbound key. |

`request_id` được dùng để Team C gửi lại mã truy vết khi báo lỗi tích hợp.

## 4. Version, score và recommendation

- `customer_score` dùng RFM-only, dải `0..100`.
- `recency_score`, `frequency_score`, `monetary_score` dùng dải `1..5`.
- `engagement_score = null`, `score_basis = RFM_ONLY`.
- Fixture v1 dùng `formula_version = sprint2-score-rfm-v1`.
- Fixture v1 dùng `data_version = sprint1`.
- Fixture v1 dùng `rule_version = "1.0"` cho active recommendation ruleset.
- Fallback dùng `SYSTEM_FALLBACK`, `NO_ELIGIBLE_RULE_MATCHED`,
  `GENERAL_OFFER`, `Ưu đãi phổ thông` và explanation đã render.
- v1 chỉ trả tối đa một recommendation; recommendation và fallback luôn có
  `rank = 1`.
- `New Customer` chỉ xuất hiện khi segmentation upstream đã xác nhận lifecycle;
  không suy diễn persona này chỉ từ `booking_count = 0`.

Team C đọc các version từ response, không hard-code vào business logic.

## 5. Authentication, timeout và retry

- Runtime yêu cầu `X-API-Key` trên mọi data route. Server đọc
  `CUSTOMER_INTELLIGENCE_API_KEY`; không dùng Bearer token và không dùng
  `TEAM_A_API_KEY` của outbound Team B -> Team A.
- `/health`, `/docs`, `/openapi.json`, `/v1/docs` và `/v1/openapi.json` là public.
- Thiếu hoặc sai client key trả `401 API_KEY_INVALID`; server thiếu hoặc blank key
  trả `503 API_AUTH_NOT_CONFIGURED`.
- Timeout đề xuất cho client là 5 giây.
- Retry tối đa 2 lần cho lỗi kết nối hoặc `502/503/504` nếu môi trường có các
  status này.
- Không retry `400`, `401`, `404`, `409`, `500` hoặc `503 API_AUTH_NOT_CONFIGURED`.

## 6. Fixture và nghiệm thu Team C

Mock OpenAPI tại `team-c-api-contract/openapi.yaml` có các fixture:

- `matched`: customer VIP, `LUXURY_PACKAGE`.
- `churn_risk`: customer Churn Risk, `WIN_BACK_OFFER`.
- `fallback`: `SYSTEM_FALLBACK` và `NO_ELIGIBLE_RULE_MATCHED`.
- `customer_not_found`: HTTP `404`.
- `data_not_ready`: HTTP `409`.

Team C nghiệm thu bằng cách gọi `summary` và `recommendation`, sau đó lưu request/
response đã khử dữ liệu nhạy cảm, thời điểm, `customer_id` fixture và các phiên
bản `data_version`/`rule_version`. Bằng chứng cuối cần chứng minh AI Concierge
hiển thị được recommendation cùng explanation.

## 7. Giới hạn và điểm mở

- `insight` tồn tại trong API v1 nhưng không bắt buộc cho AI Concierge đợt đầu.
- Inbound authentication dùng `CUSTOMER_INTELLIGENCE_API_KEY`; đây là boundary của
  API Team B phục vụ Team C và không kế thừa cơ chế xác thực Team A.
- Mock là fixture contract, không phải dữ liệu production và không dùng để ra
  quyết định kinh doanh ngoài contract.

### 7.1. Điểm mở, owner và hạn xử lý

| Điểm mở | Owner | Hạn xử lý | Có chặn mock/API v1 không? |
|---|---|---|---|
| Inbound API key cho API v1 | Team B cấu hình `CUSTOMER_INTELLIGENCE_API_KEY`; Team C gửi `X-API-Key` | Đã cập nhật trong canonical OpenAPI và API Guide | Prism mock có thể không enforce key. |
| Bằng chứng AI Concierge hiển thị kết quả | Team C Integration Owner phối hợp Cao Đặng Quốc Vương | Trước `S3-INT-02` nghiệm thu integration | Không chặn contract; là bằng chứng nghiệm thu tích hợp. |

## Tài liệu bàn giao

- [OpenAPI mock](../../../team-c-api-contract/openapi.yaml)
- [Team C README](../../../team-c-api-contract/README.md)
- [Team C Context](../../../team-c-api-contract/CONTEXT.md)
