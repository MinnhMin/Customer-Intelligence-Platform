# Context: Team C Customer Intelligence API v1

## Mục đích

Bộ contract này là mock preview contract-first để Team C tích hợp luồng AI Concierge
với Customer Intelligence Platform v1.0. Đây là mock phục vụ phát triển và
kiểm thử contract, không phải Customer Intelligence backend production.

## Phạm vi route

API v1 công bố ba route:

```text
GET /v1/customer/{id}/summary
GET /v1/customer/{id}/insight
GET /v1/customer/{id}/recommendation
```

Trong đợt tích hợp đầu tiên, **Team C chỉ tích hợp summary và
recommendation**. Route insight vẫn phải tồn tại trong contract v1 để phục vụ
consumer khác hoặc phạm vi mở rộng sau này.

Các route Sprint 2 như `/customer/{id}/profile`, `/customer/{id}/segment`,
`/customer/{id}/score` và `/segments` không phải route public của API v1.

## Envelope và authentication

Mọi response v1 dùng envelope thống nhất `{data, meta, error}`:

```json
{
  "data": {},
  "meta": {},
  "error": null
}
```

Response lỗi có `data = null` và `error` gồm `code`, `message`,
`request_id`, cùng `customer_id` nếu xác định được. `meta` mang
`as_of_date`, `data_version`, `rule_version` và `request_id`.

Production data calls require `X-API-Key` from the Team C -> Team B consumer
environment. The committed mock may ignore an empty header for contract
development, but hosted/runtime calls must populate it. This is the boundary of
API Team B serving Team C and does not inherit `TEAM_A_API_KEY`, which is the
separate Team B -> Team A outbound credential.

## Dữ liệu và version

Mock dùng shape của Sprint 2/3 để Team C phát triển client:

- `customer_score` có dải `0..100`.
- `recency_score`, `frequency_score`, `monetary_score` có dải `1..5`.
- `engagement_score = null` và `score_basis = RFM_ONLY`.
- `formula_version = sprint2-score-rfm-v1` trong fixture đại diện.
- `rule_version = "1.0"` trong fixture đại diện cho active recommendation ruleset.
- `data_version = sprint1` và `as_of_date = 2026-07-23` trong fixture đại diện.

Các giá trị trong mock là fixture contract, không phải dữ liệu production.
Team C phải đọc version và metadata từ response, không hard-code vào business
logic.

Không dùng rule `booking_count = 0 -> New Customer`: `booking_count = 0` không
đồng nghĩa customer chưa từng đặt phòng. Fixture fallback có thể mang segment
`New Customer` chỉ khi upstream đã xác nhận lifecycle; đây là evidence để đi vào
fallback, không phải active recommendation persona. `New Customer` vẫn nằm trong
`excluded_personas` cho đến khi Team A đóng lifecycle/timezone gate.

## Quy tắc tích hợp cho Team C

- Chỉ bắt buộc tích hợp `summary` và `recommendation` trong đợt đầu.
- Hiển thị recommendation theo `rank`.
- Hiển thị `rule_id`, `rule_version`, evidence và explanation.
- Có nhánh `SYSTEM_FALLBACK` khi `evidence.outcome` là
  `NO_ELIGIBLE_RULE_MATCHED`.
- Xử lý HTTP `400`, `401`, `404`, `409`, `500` và `503`. `401 API_KEY_INVALID`
  không retry; `503 API_AUTH_NOT_CONFIGURED` là lỗi misconfiguration deployment,
  không phải lý do để retry vô hạn.
- Không dùng score hoặc recommendation mock để ra quyết định kinh doanh ngoài
  contract đã thống nhất.
- `display_name` chỉ được render qua UI structured field. Team C không đưa field
  này vào prompt, `ToolResult`, model trace, log hoặc ticket. Việc redaction và
  retention cho bất kỳ model path nào được phê duyệt trong tương lai cần
  Data/Platform Owner approval.
