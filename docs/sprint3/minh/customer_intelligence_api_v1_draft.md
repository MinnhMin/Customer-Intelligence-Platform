# S3-ANL-01 - Customer Intelligence API v1 Specification

| Trường | Giá trị |
|---|---|
| **Task** | `S3-ANL-01` - Đặc tả endpoint summary, insight và recommendation có version |
| **Owner** | Nguyễn Tuấn Minh |
| **Trạng thái** | `DRAFT - CHỜ REVIEW`; không tự đánh dấu `DONE` |
| **Nguồn OpenAPI duy nhất** | [`team-c-api-contract/openapi.yaml`](../../../team-c-api-contract/openapi.yaml) |
| **Phụ thuộc** | `S3-INT-01`, `S3-C360-02`, Customer Insight API Sprint 2 |
| **Runtime** | `S3-ANL-02` |

## 1. Phạm vi

API v1 công bố đúng ba route:

```text
GET /v1/customer/{id}/summary
GET /v1/customer/{id}/insight
GET /v1/customer/{id}/recommendation
```

`team-c-api-contract/openapi.yaml` là contract/schema/example canonical duy nhất.
Tài liệu này không tạo một OpenAPI variant thứ hai. `S3-ANL-02` phải triển khai
đúng schema, response example và error reference trong file canonical.

Team C chỉ bắt buộc tích hợp `summary` và `recommendation` trong đợt đầu;
`insight` vẫn là route v1 cho consumer mở rộng.

## 2. Ánh xạ route

Tên route logic trong Sprint Book không có prefix version. Client public phải
dùng route v1 tương ứng:

| Route logic không version | Public route v1 |
|---|---|
| `GET /customer/{id}/summary` | `GET /v1/customer/{id}/summary` |
| `GET /customer/{id}/insight` | `GET /v1/customer/{id}/insight` |
| `GET /customer/{id}/recommendation` | `GET /v1/customer/{id}/recommendation` |

`servers.url` không chứa `/v1`; version chỉ xuất hiện một lần trong path.

## 3. Quy tắc tương thích trong `/v1`

### 3.1. Thay đổi tương thích ngược

Giữ nguyên `/v1` khi thay đổi không làm client hiện tại mất khả năng đọc response:

- Thêm endpoint mới dưới `/v1`.
- Thêm response field **optional** vào object chưa đóng, example, mô tả hoặc tag.
  Với object đã đóng bằng `additionalProperties: false`, việc thêm field phải phối
  hợp version/migration và không mặc định tương thích ngược.
- Thêm query parameter optional có default giữ nguyên hành vi.
- Nới lỏng validation request mà không đổi ý nghĩa field hiện tại.
- Bổ sung giá trị metadata mà client đã được yêu cầu đọc động.

Không được biến field optional thành required hoặc đổi nghĩa field hiện tại dưới
danh nghĩa thay đổi tương thích ngược.

### 3.2. Thay đổi phá vỡ tương thích

Các thay đổi sau phá vỡ `/v1`:

- Xóa hoặc đổi tên field.
- Đổi kiểu dữ liệu, shape hoặc vị trí field.
- Đổi `required`/`nullable` theo hướng chặt hơn.
- Đổi envelope, HTTP status mapping hoặc ý nghĩa `error.code`.
- Đổi path, method hoặc quy tắc validation `{id}`.
- Đổi thang điểm, đơn vị hoặc ngữ nghĩa `customer_score`/`rule_version`.
- Biến evidence optional thành required sau khi client đã tích hợp.

### 3.3. Khi nào tạo `/v2`

Tạo `/v2` khi có ít nhất một thay đổi phá vỡ tương thích nêu trên, đặc biệt khi:

1. Envelope hoặc error contract thay đổi.
2. Field bị xóa, đổi tên, đổi kiểu hoặc đổi required/nullable.
3. Quy tắc `{id}` hoặc ánh xạ path/status thay đổi.
4. Score đổi thang/ý nghĩa, hoặc recommendation evidence đổi shape bắt buộc.

Chỉ bump `data_version`, `rule_version` hoặc `formula_version` không tự tạo `/v2`
nếu response shape và ngữ nghĩa contract vẫn giữ nguyên. `/v1` và `/v2` phải có
thời gian chạy song song theo thỏa thuận với Team C.

Trong v1, `meta` là nguồn canonical và các giá trị metadata response-level lặp
trong `data` phải bằng `meta`. Xóa metadata response-level khỏi `data` là thay
đổi breaking và chỉ thực hiện trong `/v2` cùng migration note cho Team C.

## 4. Contract đã chốt

Mọi response dùng envelope:

Canonical envelope là `{data, meta, error}`.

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

Error dùng `data = null`, `meta` và `error` với `code`, `message`, `request_id`
và `customer_id` nếu xác định được. Mã lỗi v1 là:

| HTTP | Code |
|---:|---|
| `400` | `INVALID_CUSTOMER_ID` |
| `404` | `CUSTOMER_NOT_FOUND` |
| `409` | `DATA_NOT_READY` |
| `500` | `INTERNAL_ERROR` |

`id` là path string khớp pattern `^[1-9][0-9]*$`: chỉ chữ số ASCII, không dấu,
không leading zero, không whitespace, không Unicode digit. ID hợp lệ nhưng không
tồn tại trả `404`.

## 5. Response rules

- `customer_score` là RFM-only `0..100`; `recency_score`, `frequency_score` và `monetary_score` là `1..5`.
- `engagement_score` luôn là `null`; `score_basis` là `RFM_ONLY`.
- `formula_version` của fixture là `sprint2-score-rfm-v1`.
- `data_version` của fixture là `sprint1`; active recommendation `rule_version` là `"1.0"`.
- `insight.data.rule_version` có mặt và có nghĩa là active recommendation ruleset version.
- `segment.value` dùng sáu giá trị canonical: `VIP`, `High Value`, `Potential`, `New Customer`, `Inactive`, `Churn Risk`.
- `/recommendation` trả tối đa một item; item và fallback luôn có `rank: 1`.
- Fallback dùng `SYSTEM_FALLBACK`, `NO_ELIGIBLE_RULE_MATCHED`, `GENERAL_OFFER`, `Ưu đãi phổ thông`, `evidence.detail` và explanation đã render.
- `New Customer` chỉ được đưa vào evidence khi segmentation upstream đã xác nhận lifecycle; không suy diễn chỉ từ `booking_count = 0`.

## 6. PII, authentication và retry

- Không trả email, phone hoặc ngày sinh đầy đủ.
- Runtime data route yêu cầu `X-API-Key` với secret server
  `CUSTOMER_INTELLIGENCE_API_KEY`; không dùng Bearer token và không dùng
  `TEAM_A_API_KEY` của outbound Team B -> Team A.
- Thiếu hoặc sai client key trả `401 API_KEY_INVALID`; server thiếu hoặc blank key
  trả `503 API_AUTH_NOT_CONFIGURED`. Prism mock có thể không enforce key để hỗ trợ
  contract-first development.
- Client không retry `400`, `401`, `404`, `409`, `500` hoặc `503
  API_AUTH_NOT_CONFIGURED`; retry kết nối hoặc `502/503/504` tối đa 2 lần theo
  contract Team C khi đó là gateway/deployment error.

## 7. Bằng chứng và trạng thái

Contract tests là test tài liệu/schema, chưa phải test runtime API. `S3-ANL-01`
chỉ chuyển `DONE` sau khi Owner và Team C review canonical OpenAPI, fixture,
error handling và dependency `S3-INT-01`.

Tài liệu liên quan:

- [`S3-INT-01` API Contract](../vuong020304/customer_intelligence_api_contract_v1.md)
- [`S3-INT-01` Team C alignment](../vuong020304/team_c_api_contract_alignment.md)
- [`S3-C360-02` ruleset](../vuong020304/recommendation_rules_v1.yaml)
