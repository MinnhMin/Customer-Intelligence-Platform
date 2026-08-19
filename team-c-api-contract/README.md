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

Mock không authentication, không yêu cầu đăng nhập, không có database và không chứa dữ liệu
production.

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

Error có `code`, `message`, `request_id` và `customer_id` nếu có. Mock không
authentication; không gửi API key hoặc Bearer token.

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
| `404` | `CUSTOMER_NOT_FOUND` | Customer không có trong snapshot. |
| `409` | `DATA_NOT_READY` | Snapshot, score dataset hoặc ruleset chưa sẵn sàng. |
| `500` | `INTERNAL_ERROR` | Lỗi service ngoài dự kiến. |

Không retry `400`, `404`, `409`, `500`. Client có thể retry tối đa 2 lần cho lỗi
kết nối hoặc `502/503/504` khi môi trường triển khai có các status này.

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
- Authentication chưa bật trên Prism mock và trên demo runtime v1. Security scheme
  production do Lead/Platform Owner quyết định, không kế thừa cơ chế xác thực của
  API dữ liệu Team A.
- Score và recommendation trong mock là fixture để kiểm tra mapping, loading,
  fallback và error handling; không phải quyết định kinh doanh production.
- Chi tiết contract nằm trong `openapi.yaml` và `CONTEXT.md`.
