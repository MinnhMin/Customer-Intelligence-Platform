# Customer Intelligence API v1 Mock

Mock contract-first cho Team C tích hợp AI Concierge với Customer Intelligence
Platform v1.0.

> **Bắt đầu tích hợp:** đọc [Team C Integration Guide v1.0](../docs/sprint3/vuong020304/team_c_integration_guide_v1.md) trước. File này chỉ hướng dẫn chạy mock.

## Phạm vi API

API v1 công bố ba route:

```text
GET /v1/customer/{id}/summary
GET /v1/customer/{id}/insight
GET /v1/customer/{id}/recommendation
```

Team C chỉ tích hợp summary và recommendation trong đợt đầu. Insight là route
v1 dành cho consumer mở rộng.

Mock có thể bỏ qua header authentication để phục vụ contract development, không có database
và không chứa dữ liệu production. Runtime/hosted production yêu cầu `X-API-Key`.

## Chạy mock

Yêu cầu Docker Desktop và port `4010` còn trống:

```powershell
docker compose -f team-c-api-contract/docker-compose.yml up
```

Base URL:

```text
http://localhost:4010
```

Dừng server:

```powershell
docker compose -f team-c-api-contract/docker-compose.yml down
```

## Envelope v1

Success và error dùng chung envelope `{data, meta, error}`:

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

Error có `code`, `message`, `request_id` và `customer_id` nếu có. Production data
calls gửi `X-API-Key`; không dùng Bearer token và không dùng `TEAM_A_API_KEY` của
chiều Team B -> Team A.

## Authentication boundary

Prism mock tiếp tục trả examples khi `customerIntelligenceApiKey` rỗng để Team C
phát triển contract. Với runtime production, mỗi consumer đặt key trong
environment riêng và gửi header:

```powershell
$env:CUSTOMER_INTELLIGENCE_API_KEY = "<private runtime value>"
curl.exe "https://customer-intelligence.duckdns.org/v1/customer/1/summary" `
  -H "X-API-Key: $env:CUSTOMER_INTELLIGENCE_API_KEY"
```

Không commit giá trị thật. Thiếu hoặc sai key trả `401 API_KEY_INVALID`; `503
API_AUTH_NOT_CONFIGURED` nghĩa là API deployment chưa được cấu hình key. `401`
không retry; `503` là misconfiguration cần sửa ở runtime.

## Scenario và fixture

Prism chọn response example bằng header `Prefer`. Header này chỉ phục vụ mock,
không phải một phần của API production.

| Scenario | Customer | Route | Mục đích |
|---|---:|---|---|
| `matched` | `1001` | summary/recommendation/insight | VIP, score RFM và Luxury Resort Package. |
| `churn_risk` | `1004` | summary/recommendation | Churn Risk và Win-back Offer. |
| `fallback` | `1002` | summary/recommendation/insight | New Customer đã được segmentation xác nhận theo lifecycle; recommendation dùng `SYSTEM_FALLBACK`. |
| `customer_not_found` | `9999` | mọi route customer | Kiểm tra HTTP `404`. |
| `data_not_ready` | `1001` | mọi route customer | Kiểm tra HTTP `409`. |

## Gọi Summary API

```powershell
curl.exe "http://localhost:4010/v1/customer/1001/summary" `
  -H "Prefer: example=matched"

curl.exe "http://localhost:4010/v1/customer/1004/summary" `
  -H "Prefer: example=churn_risk"

curl.exe "http://localhost:4010/v1/customer/1002/summary" `
  -H "Prefer: example=fallback"
```

Summary gồm segment, score RFM, favorite hotel/location, last booking, primary
recommendation, explanation và `display_name` rút gọn. Không trả email hoặc phone.

## Gọi Recommendation API

```powershell
curl.exe "http://localhost:4010/v1/customer/1001/recommendation" `
  -H "Prefer: example=matched"

curl.exe "http://localhost:4010/v1/customer/1004/recommendation" `
  -H "Prefer: example=churn_risk"

curl.exe "http://localhost:4010/v1/customer/1002/recommendation" `
  -H "Prefer: example=fallback"
```

Mỗi item trong `recommendations[]` có `rank`, `code`, `title`, `rule_id`,
`rule_version`, `evidence` và `explanation`.

## Gọi Insight API

Insight không thuộc phạm vi tích hợp bắt buộc của Team C đợt đầu:

```powershell
curl.exe "http://localhost:4010/v1/customer/1001/insight" `
  -H "Prefer: example=matched"
```

Insight gồm profile, feature, segment, RFM score, formula/data/rule version và
as-of date.

## Kiểm tra lỗi

```powershell
curl.exe "http://localhost:4010/v1/customer/9999/summary" `
  -H "Prefer: code=404, example=customer_not_found"

curl.exe "http://localhost:4010/v1/customer/abc/summary" `
  -H "Prefer: code=400, example=invalid_customer_id"

curl.exe "http://localhost:4010/v1/customer/1001/summary" `
  -H "Prefer: code=409, example=data_not_ready"

curl.exe "http://localhost:4010/v1/customer/1001/summary" `
  -H "Prefer: code=500, example=internal_error"
```

Các mã lỗi v1:

| HTTP | Code | Ý nghĩa |
|---:|---|---|
| `400` | `INVALID_CUSTOMER_ID` | ID không phải số nguyên dương. |
| `401` | `API_KEY_INVALID` | Header `X-API-Key` thiếu hoặc không đúng; không retry. |
| `404` | `CUSTOMER_NOT_FOUND` | Customer không có trong snapshot. |
| `409` | `DATA_NOT_READY` | Snapshot, score dataset hoặc ruleset chưa sẵn sàng. |
| `500` | `INTERNAL_ERROR` | Lỗi service ngoài dự kiến. |
| `503` | `API_AUTH_NOT_CONFIGURED` | Runtime chưa có inbound key; sửa deployment, không retry mù. |

Không retry `400`, `401`, `404`, `409`, `500`, `503`. Client có thể retry tối đa 2 lần cho lỗi
kết nối hoặc `502/503/504` khi môi trường triển khai có các status này.

## Postman collection for Team C

Hai file trong thư mục này:

| File | Vai trò |
|---|---|
| `Customer_Intelligence_API_v1.postman_collection.json` | Collection v2.1: bảy request trên ba route v1, kèm test script |
| `Customer_Intelligence_API_v1.postman_environment.example.json` | Environment mẫu trỏ vào Prism mock; chỉ chứa biến không nhạy cảm |

### Nhận bộ Postman

Team C lấy hai file JSON từ commit/tag Team B phát hành hoặc từ gói bàn giao,
rồi lưu chúng trên máy của mình trước khi import.

### Import collection và environment

1. Trong Postman, chọn **Import** → **Files** hoặc **Upload Files**.
2. Chọn `Customer_Intelligence_API_v1.postman_collection.json` trên máy của bạn.
3. Lặp lại qua **Import** → **Files** với
   `Customer_Intelligence_API_v1.postman_environment.example.json`.
4. Không dán **đường dẫn file Windows** vào ô `Paste cURL, gRPCurl, Raw text or URL`;
   ô đó nhận nguyên lệnh cURL, không nhận đường dẫn file và sẽ báo `Incorrect format`.
   Muốn import một request từ cURL, xem mục [Import nhanh một request từ cURL](#import-nhanh-một-request-từ-curl).
5. Chọn environment vừa import, rồi đặt `baseUrl` theo Prism hoặc runtime Team B.
6. Gửi ba request trong folder `Happy path`.
7. Mở tab **Tests** của từng request để xem assertion đã chạy.

`baseUrl` **chỉ là origin, không gồm `/v1`**. `openapi.yaml` khai `servers: [{url: /}]` và mọi path
bắt đầu bằng `/v1`, nên `/v1` thuộc request path. Đặt `/v1` ở cả hai nơi sẽ thành `/v1/v1/...` và trả `404`.

### Import nhanh một request từ cURL

Nếu chỉ cần thử nhanh một route, Team C có thể copy **toàn bộ một lệnh `curl.exe`** ở các mục
[Gọi Summary API](#gọi-summary-api), [Gọi Recommendation API](#gọi-recommendation-api) hoặc
[Gọi Insight API](#gọi-insight-api), rồi trong Postman chọn **Import** và dán lệnh vào ô
`Paste cURL, gRPCurl, Raw text or URL`.

Cách này chỉ tạo **một request**; không tạo environment, folder hay test script. Dùng collection
và environment ở trên khi cần chạy đủ bộ kiểm tra. Không dán đường dẫn file vào ô này.

### Bốn folder

| Folder | Request | Chạy được ở đâu |
|---|---|---|
| `Happy path` | summary, recommendation, insight - `200` | Prism và runtime |
| `Public errors` | `400 INVALID_CUSTOMER_ID`, `404 CUSTOMER_NOT_FOUND` | Prism và runtime |
| `Data readiness` | `409 DATA_NOT_READY` | Prism qua `Prefer`; runtime chỉ trả `409` khi snapshot, score dataset hoặc ruleset chưa sẵn sàng - trên runtime khỏe mạnh request này trả `200` và test đỏ đúng như thiết kế |
| `Mock-only scenarios` | `500 INTERNAL_ERROR` | **Chỉ Prism.** Không chạy vào hosted, và không coi kết quả xanh ở đây là bằng chứng về runtime |

Header `Prefer` trong ba folder lỗi là cơ chế chọn example của Prism, không thuộc contract
production; runtime không phải Prism sẽ bỏ qua nó.

### Environment và credential

- Environment example có thêm `customerIntelligenceApiKey` nhưng để rỗng; chỉ
  consumer private runtime mới được populate. Không commit giá trị thật hoặc
  `TEAM_A_API_KEY`.
- **Team C tự tạo environment runtime riêng** khi gọi API hosted: đổi `baseUrl` và đặt `customerId` theo snapshot đang phục vụ. Các ID `1001` / `1002` / `1004` / `9999` là fixture của Prism; hosted demo dùng fixture `1`.
- Collection gắn `X-API-Key: {{customerIntelligenceApiKey}}` cho mọi data request.
  Prism có thể bỏ qua giá trị rỗng; hosted/runtime production yêu cầu consumer
  populate biến trong environment riêng. Không gắn `Authorization` hoặc cookie.

### Hướng gọi

Collection này là **Team C → API v1 của Team B**. Nó không phải client cho chiều Team B → Team A,
và không nhận API key của Team A.

### Contract và tài liệu liên quan

- [`openapi.yaml`](openapi.yaml) là contract canonical duy nhất. Collection chỉ là công cụ gọi thử; khi hai bên lệch nhau thì sửa collection, không sửa contract theo collection.
- [API Usage v1](../docs/sprint3/minh/customer_intelligence_api_usage_v1.md) - hướng dẫn runtime.
- [Team C Integration Guide v1.0](../docs/sprint3/vuong020304/team_c_integration_guide_v1.md) - đọc trước khi tích hợp.

### Giới hạn

- Test script chỉ kiểm status, envelope `{data, meta, error}`, khối `meta`, tên field và enum lấy từ `openapi.yaml`. Không assert score, segment, recommendation code, run ID hay count, nên không phụ thuộc seed hay artifact của một snapshot cụ thể.
- Collection phục vụ **consumer testing**. Nó không thay bằng chứng tích hợp `S3-INT-02`, và không xác lập consumer caller identity.

## Fallback

Khi không có rule đủ điều kiện, response vẫn thành công nhưng recommendation có:

```text
rule_id = SYSTEM_FALLBACK
evidence.outcome = NO_ELIGIBLE_RULE_MATCHED
evidence.detail = Không có rule đủ điều kiện nào khớp customer.
recommendation.code = GENERAL_OFFER
recommendation.title = Ưu đãi phổ thông
```

AI Concierge phải hiển thị explanation fallback, không tự suy diễn offer khác.

## Version và giới hạn

- `customer_score` là RFM-only `0..100`; `engagement_score` hiện là `null`.
- Active ruleset v1 dùng `rule_version = "1.0"`; segmentation vẫn có version riêng
  trong `segment.rule_version`.
- Prism mock có thể bỏ qua authentication header, còn runtime production yêu cầu
  `X-API-Key`. Đây là Team C -> Team B inbound auth, không kế thừa
  `TEAM_A_API_KEY` của chiều Team B -> Team A.
- Score và recommendation trong mock là fixture để kiểm tra mapping, loading,
  fallback và error handling; không phải quyết định kinh doanh production.
- Chi tiết contract nằm trong `openapi.yaml` và `CONTEXT.md`.
