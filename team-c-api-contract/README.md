# Team C Customer Intelligence API Mock

Contract-first mock để Team C tích hợp AI Concierge với đúng hai API:

```text
GET /v1/customer/{id}/summary
GET /v1/customer/{id}/recommendation
```

Đây là mock preview chạy bằng Stoplight Prism. Không có database,
authentication hoặc dữ liệu production.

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

## Các scenario

Prism chọn response example bằng header `Prefer` trong lúc tích hợp mock.
Client của Team C chỉ cần gọi route; header này không phải một phần của API
production.

| Scenario | Customer | Mục đích |
|---|---:|---|
| `matched` | `1001` | Tier Gold experimental và recommendation khớp. |
| `low_tier` | `1002` | Tier Bronze experimental với recommendation preview. |
| `fallback` | `1003` | Không có rule chuyên biệt, trả `SYSTEM_FALLBACK`. |
| `customer_not_found` | `9999` | Kiểm tra error envelope HTTP `404`. |

## Gọi Summary API

```powershell
curl.exe "http://localhost:4010/v1/customer/1001/summary" `
  -H "Prefer: example=matched"

curl.exe "http://localhost:4010/v1/customer/1002/summary" `
  -H "Prefer: example=low_tier"

curl.exe "http://localhost:4010/v1/customer/1003/summary" `
  -H "Prefer: example=fallback"
```

Summary không trả email hoặc phone. Score preview dùng `score_scale = "3..15"`
và luôn có `formula_version`.

## Gọi Recommendation API

```powershell
curl.exe "http://localhost:4010/v1/customer/1001/recommendation" `
  -H "Prefer: example=matched"

curl.exe "http://localhost:4010/v1/customer/1002/recommendation" `
  -H "Prefer: example=low_tier"

curl.exe "http://localhost:4010/v1/customer/1003/recommendation" `
  -H "Prefer: example=fallback"
```

Mỗi item trong `recommendations[]` có `rank`, `code`, `title`, `rule_id`,
`rule_version`, `evidence` và `explanation`.

## Kiểm tra lỗi

```powershell
curl.exe "http://localhost:4010/v1/customer/9999/summary" `
  -H "Prefer: code=404, example=customer_not_found"
```

Response:

```json
{
  "success": false,
  "code": "CUSTOMER_NOT_FOUND",
  "message": "Customer 9999 was not found.",
  "data": null
}
```

## Quy ước contract

- Public routes dùng prefix `/v1`.
- Success và error dùng envelope `success/message/data`.
- Summary chỉ trả display name, không trả email hoặc phone.
- Recommendation luôn trả mảng `recommendations[]`, kể cả chỉ có một item.
- Fallback dùng `rule_id = SYSTEM_FALLBACK` và
  `outcome = NO_ELIGIBLE_RULE_MATCHED`.
- Summary và recommendation cùng scenario khớp `customer_id`, `as_of_date`,
  `data_version` và `rule_version`.
- Các giá trị score, tier và recommendation là preview; Team C không dùng chúng
  như business rule production.

Chi tiết ranh giới Sprint 1 và Sprint 2/3 ở `CONTEXT.md`.
