# S3-DOC-01: Team C Integration Guide v1.0

## 1. Định danh

| Trường | Giá trị |
|---|---|
| Task | `S3-DOC-01` |
| Owner | Cao Đặng Quốc Vương |
| Trạng thái | `DONE` |
| Contract version | `customer-intelligence-api-v1.0` |
| OpenAPI `info.version` | `1.0.0` |
| Đối tượng đọc | Team C Integration Owner |
| Ngày phát hành | `2026-08-19` |

Guide này là entry point để Team C bắt đầu tích hợp AI Concierge. Schema và ví dụ
canonical nằm trong contract; các quyết định đã chốt được dẫn link thay vì chép lại.

## 2. Bản đồ tài liệu

| Cần gì | Đọc |
|---|---|
| Schema, envelope, error code chi tiết, ví dụ curl | `../minh/customer_intelligence_api_usage_v1.md` |
| Contract canonical, nguồn schema duy nhất | `../../../team-c-api-contract/openapi.yaml` |
| Chạy Prism mock offline | `../../../team-c-api-contract/README.md` |
| Quy tắc tích hợp phía Team C | `../../../team-c-api-contract/CONTEXT.md` |
| Quyết định contract và điểm mở | `team_c_api_contract_alignment.md` |

Đọc API Guide trước khi triển khai parser response. Guide này chỉ bổ sung luồng
hiển thị AI Concierge, bảng hành động UI và checklist ký nhận.

## 3. Quickstart

1. Chạy mock offline từ thư mục repository:

   ```powershell
   docker compose -f team-c-api-contract/docker-compose.yml up
   ```

   Mock dùng base URL `http://localhost:4010`. Swagger hosted dùng
   `https://customer-intelligence.duckdns.org/v1/docs`.

2. Kiểm tra public probe và gọi data route với inbound key:

   ```powershell
   $baseUrl = "https://customer-intelligence.duckdns.org"
   $env:CUSTOMER_INTELLIGENCE_API_KEY = "<private runtime value>"
   curl.exe -i --connect-timeout 5 --max-time 90 "$baseUrl/api/health"
   # Health của API không yêu cầu key và phải trả 200.
   # Đừng gọi "$baseUrl/health": đường dẫn đó rơi vào Dashboard, không phải API.

   curl.exe -i --connect-timeout 5 --max-time 90 `
     -H "X-API-Key: $env:CUSTOMER_INTELLIGENCE_API_KEY" `
     "$baseUrl/v1/customer/abc/summary"
   # Kỳ vọng theo contract: 400, error.code=INVALID_CUSTOMER_ID

   curl.exe -i --connect-timeout 5 --max-time 90 `
     -H "X-API-Key: $env:CUSTOMER_INTELLIGENCE_API_KEY" `
     "$baseUrl/v1/customer/<known_absent_customer_id>/summary"
   # Kỳ vọng 404, error.code=CUSTOMER_NOT_FOUND -- CHỈ khi ID đó đã được xác nhận
   # là không có trong snapshot đang phục vụ. Xem ghi chú bên dưới.
   ```

**Chỉ nhánh `400` là xác định tuyệt đối:** `abc` sai định dạng nên luôn trả
`400 INVALID_CUSTOMER_ID`, không phụ thuộc dữ liệu. Nhánh `404` có điều kiện — nó chỉ
đúng khi ID được gọi thật sự vắng mặt trong snapshot đang phục vụ. Receipt hosted smoke
**không ghi customer ID nào**, và snapshot đổi sau mỗi lần publish, nên guide này không
nêu một con số cụ thể: Team C **tự xác nhận** một ID vắng mặt rồi mới kỳ vọng `404`. Nếu
ID đó lại có trong snapshot thì `200` hoặc `409` mới là response đúng, không phải lỗi
runtime.

PowerShell dùng `curl.exe`, không dùng alias `curl`. `--max-time 90` chỉ dùng cho
operational smoke hoặc manual probe, không phải timeout client production; ranh giới này đã
được duyệt và giữ nguyên, dù lý do ban đầu của nó — cold start của Render Free — không còn
đúng với runtime EC2 hiện hành. Runtime hosted **không có SLA**: một EC2 duy nhất, mỗi
service một container, không replica, không failover.

**Health của API là `/api/health`.** Theo `Caddyfile`, Caddy chỉ route `/v1`, `/v1/*`,
`/api`, `/api/*` và `/openapi.json` sang API; mọi đường dẫn khác — kể cả `/health` và
`/docs` — rơi vào Dashboard. Gọi `/health` trên hostname công khai có thể trả `200`
trong khi API đã chết.

## 4. Endpoint và phạm vi đợt đầu

| Route | Đợt đầu |
|---|---|
| `/v1/customer/{id}/summary` | Bắt buộc |
| `/v1/customer/{id}/recommendation` | Bắt buộc |
| `/v1/customer/{id}/insight` | Không bắt buộc |

`{id}` là chuỗi khớp `^[1-9][0-9]*$`. Route `insight` vẫn có trong API v1 cho
consumer mở rộng. Team B chủ đích để nó dùng chung Recommendation Dataset với
`summary`/`recommendation`, nhằm giữ snapshot nhất quán; vì vậy nó không khả dụng
sớm hơn hai route bắt buộc.

Mọi response của ba data endpoint `/v1/customer/{id}/...` dùng envelope
`{data, meta, error}`. Thành công có `error = null`; lỗi có `data = null` và
`error.code`, `error.message`, `error.request_id`. Hai route tài liệu
`/v1/openapi.json` và `/v1/docs` nằm ngoài envelope, không mang snapshot.

## 5. Authentication

Production data calls dùng `X-API-Key` với giá trị được Team C lưu trong private
runtime environment. Prism mock có thể bỏ qua header khi biến mẫu rỗng để không
chặn contract development. `TEAM_A_API_KEY` là credential khác của chiều Team B
-> Team A, không được dùng cho Team C -> Team B.

Tạo key mà không ghi giá trị vào repository:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Mọi data route không có key hoặc có key sai trả `401 API_KEY_INVALID`, không retry.
`503 API_AUTH_NOT_CONFIGURED` nghĩa là deployment chưa cấu hình key, cần sửa secret
trên API service trước khi gọi lại; không retry mù.

## 6. Timeout và retry

- Client runtime bình thường timeout `5 giây`.
- `--max-time 90` chỉ dùng cho smoke test/warm-up demo, không áp dụng cho client
  production.
- Retry tối đa 2 lần chỉ áp dụng cho lỗi kết nối hoặc `502/503/504` do gateway
  xác định rõ là lỗi hạ tầng, ngoài application contract. `503
  API_AUTH_NOT_CONFIGURED` từ application là misconfiguration và không được retry mù.
- Không retry `400`, `401`, `404`, `409`, `500`, `503`; các mã này cần hành động
  theo `error.code`, không phải gọi lại mù.
- Gửi `request_id` khi báo lỗi cho Team B; không gửi thêm dữ liệu định danh nhạy
  cảm.

## 7. Error handling

Client phân nhánh theo `error.code`, không theo `message` vì message là văn bản
tự do và có thể thay đổi.

| HTTP | `code` | Team C làm gì |
|---|---|---|
| `400` | `INVALID_CUSTOMER_ID` | Sửa request theo pattern ID. Không retry. |
| `401` | `API_KEY_INVALID` | Nạp `CUSTOMER_INTELLIGENCE_API_KEY` trong private environment và gửi `X-API-Key`. Không retry. |
| `404` | `CUSTOMER_NOT_FOUND` | Hiển thị trạng thái không có dữ liệu customer. Không retry. |
| `409` | `DATA_NOT_READY` | Hiển thị trạng thái unavailable; không render recommendation hoặc fallback. Không retry. |
| `500` | `INTERNAL_ERROR` | Hiển thị lỗi dịch vụ, lưu `request_id` và gửi Team B. Không retry. |
| `503` | `API_AUTH_NOT_CONFIGURED` | Deployment thiếu inbound key; báo Team B/Platform Owner và sửa cấu hình. Không retry mù. |

`401` và `503` không được gộp: `401` là credential của caller thiếu/sai; `503` là
deployment chưa cấu hình inbound key. `409` nghĩa là dữ liệu chưa sẵn sàng; `500`
nghĩa là service không thể tin cậy kết quả. Enum lỗi v1 đóng, có sáu giá trị trong
bảng trên.

## 8. Luồng hiển thị trong AI Concierge

| Nguồn | Field | Hiển thị |
|---|---|---|
| `summary` | `data.display_name` | Tên hiển thị |
| `summary` | `data.segment.value` | Nhãn segment |
| `summary` | `data.primary_recommendation.title` | Gợi ý chính |
| `summary` | `data.primary_recommendation.explanation` | Lý do gợi ý |
| `recommendation` | `data.recommendations[0].rank` | Một item duy nhất, `rank = 1` |
| `recommendation` | `data.recommendations[].title` | Tiêu đề gợi ý |
| `recommendation` | `data.recommendations[].explanation` | Lý do gợi ý |
| `recommendation` | `data.recommendations[].rule_id`, `.rule_version` | Dấu vết giải thích được, hiển thị hoặc log |
| `recommendation` | `data.recommendations[].evidence.outcome` | Rẽ nhánh fallback |

Các ràng buộc UI:

- **Nhánh fallback:** `evidence.outcome = NO_ELIGIBLE_RULE_MATCHED`, cùng
  `rule_id = SYSTEM_FALLBACK`, `code = GENERAL_OFFER`, `title = Ưu đãi phổ thông`,
  là response thành công HTTP `200`. Hiển thị như recommendation bình thường,
  không hiển thị như lỗi và không ẩn đi.
- **Trường định danh:** v1 chỉ dùng `customer_id` và `display_name` làm thuộc
  tính định danh. Segment, score, favorite hotel, recommendation và metadata là
  dữ liệu nghiệp vụ. Không ghép email, phone hoặc ngày sinh từ nguồn khác vào
  payload v1.
- **Version:** đọc `meta.as_of_date`, `meta.data_version` và
  `meta.rule_version`; không hard-code vào business logic.
- **Precedence metadata:** `meta` là nguồn canonical cho metadata response. Nếu
  field trùng trong `data` lệch `meta`, không render response như thành công; giữ
  `request_id` và báo Team B.
- **Hai không gian version:** `data.segment.rule_version` là version
  segmentation, còn `meta.rule_version` là version recommendation ruleset; không
  giả định hai giá trị này bằng nhau.
- **Logging:** không log `display_name` trong log, trace hoặc ticket. Khi đối soát
  chỉ gửi `customer_id`, `request_id`, HTTP status/error code, thời điểm và version.
- **LLM boundary:** `display_name` chỉ được render qua UI structured field. Team C
  không đưa field này vào prompt, `ToolResult`, model trace, log hoặc ticket.
  Việc redaction và retention cho bất kỳ model path nào được phê duyệt trong tương lai
  cần Data/Platform Owner approval.

## 9. Fixture nghiệm thu

Các scenario canonical của Prism mock:

| Scenario | Customer | Dùng để kiểm |
|---|---:|---|
| `matched` | `1001` | Summary/recommendation hợp lệ cho VIP |
| `churn_risk` | `1004` | Recommendation giữ chân cho Churn Risk |
| `fallback` | `1002` | Nhánh `SYSTEM_FALLBACK` và explanation fallback |
| `customer_not_found` | `9999` | Xử lý `404` |
| `data_not_ready` | `1001` | Xử lý `409` |

Customer fixture trên hosted demo là `1`; các ID trong bảng là fixture của Prism
mock. Header `Prefer: example=<scenario>` chỉ phục vụ mock, không phải contract
production.

Các lệnh Prism cho fallback và lỗi:

```powershell
curl.exe "http://localhost:4010/v1/customer/1002/recommendation" `
  -H "Prefer: example=fallback"

curl.exe "http://localhost:4010/v1/customer/1001/summary" `
  -H "Prefer: code=409, example=data_not_ready"

curl.exe "http://localhost:4010/v1/customer/1001/summary" `
  -H "Prefer: code=500, example=internal_error"
```

Lệnh cuối phải trả HTTP `500` với `error.code = INTERNAL_ERROR`; client không
retry và giữ `request_id` để đối soát.

## 10. Checklist Team C xác nhận

Team C tick checklist này khi xác nhận “đủ thông tin để bắt đầu tích hợp”:

- [ ] Đã chạy được Prism mock hoặc hosted smoke case.
- [ ] Đã hiểu và gọi được hai route bắt buộc: `summary` và `recommendation`.
- [ ] Đã code sáu nhánh `error.code` và không retry sai chính sách.
- [ ] Đã code nhánh fallback như response thành công `200`.
- [ ] Đã hiển thị explanation cho chính xác một recommendation với `rank = 1`.
- [ ] Đã đọc version từ `meta`, không hard-code version fixture.

Bằng chứng nộp cho `S3-INT-02`: request/response đã khử trường định danh,
thời điểm gọi, customer fixture, `data_version`, `rule_version` và ảnh chụp
hoặc kết quả AI Concierge hiển thị summary/recommendation cùng explanation.

Guide được đánh dấu `DONE` theo chỉ đạo owner. Team C vẫn cần nộp bằng chứng AI
Concierge tại `S3-INT-02`; Team B không tự ký thay bằng chứng đó.

## 11. Giới hạn đã biết

- Dữ liệu Prism là synthetic, không phải khách hàng thật; không dùng score hoặc
  recommendation mock để ra quyết định kinh doanh production.
- Runtime hosted hiện chạy trên **AWS EC2**, không còn là demo Render. Không có SLA:
  một EC2 duy nhất, không replica, không failover.
- **Bằng chứng lịch sử, đo trên host demo Render cũ.** Probe hosted ngày `2026-08-19`
  đạt `summary=200`, `insight=200`, `recommendation=200`, `invalid=400`,
  `not-found=404`, `docs=200` và `openapi=200`. Hai lỗi `400` và `404` có `error.code`
  tương ứng theo contract. Con số này mô tả host cũ, **không** phải host EC2 hiện hành —
  đáng chú ý là `docs=200` không còn đúng trên host mới, vì `/docs` không được route
  sang API.
- **Bằng chứng trên host hiện hành** nằm ở receipt ops, không phải ở tài liệu này:
  `docs/ops/evidence/hosted-smoke-20260826T051104Z/` (ba route v1 và `/api/health` trả
  `200`) và `docs/ops/evidence/isolated-readiness-20260826T041629Z/` (trạng thái chưa
  publish trả `409 DATA_NOT_READY`). Cả hai đều tự ghi rõ **không** phải Team C
  acceptance evidence.
- Prism có thể bỏ qua header cho development, nhưng runtime production yêu cầu
  `X-API-Key`; cập nhật canonical OpenAPI trước khi đổi consumer.

## Tài liệu liên quan

- [API Guide v1.0](../minh/customer_intelligence_api_usage_v1.md)
- [OpenAPI canonical](../../../team-c-api-contract/openapi.yaml)
- [Team C Context](../../../team-c-api-contract/CONTEXT.md)
- [S3-INT-01: Biên bản thống nhất API với Team C](team_c_api_contract_alignment.md)
- [Team C API contract README](../../../team-c-api-contract/README.md)
