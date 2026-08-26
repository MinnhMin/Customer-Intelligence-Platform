# S3-ANL-03 - Customer Intelligence API v1.0 Usage Guide

| Trường | Giá trị |
|---|---|
| **Task** | `S3-ANL-03` - Publish Swagger v1 và API Guide runtime |
| **Đối tượng** | Consumer gọi runtime thật, trước hết là Team C (AI Concierge) |
| **Contract canonical** | [`team-c-api-contract/openapi.yaml`](../../../team-c-api-contract/openapi.yaml) |
| **Phiên bản contract** | `1.0.0` |
| **Quan hệ với mock** | [`team-c-api-contract/README.md`](../../../team-c-api-contract/README.md) hướng dẫn Prism mock; tài liệu này hướng dẫn runtime |

Tài liệu này mô tả cách gọi Customer Intelligence API v1 trên runtime thật. Nó
không thay thế guide Prism mock: mock dùng để phát triển client offline, runtime
dùng để tích hợp và nghiệm thu. Cả hai đọc chung một contract canonical, nên
schema, envelope và error code giống hệt nhau.

## 1. Base URL và Swagger

| Mục | URL |
|---|---|
| **Base URL runtime hiện hành** | `https://customer-intelligence.duckdns.org` |
| Swagger UI v1 | `<base>/v1/docs` |
| OpenAPI v1 (JSON) | `<base>/v1/openapi.json` |
| OpenAPI Sprint 2 (không phải v1) | `<base>/openapi.json` |
| Health của API | `<base>/api/health` |

Runtime chạy trên **AWS EC2**, dựng bằng `docker-compose.production.yml` (container API,
container Dashboard, Caddy làm reverse proxy). Theo `Caddyfile`, Caddy route `/v1`, `/v1/*`,
`/api`, `/api/*` và `/openapi.json` sang API, còn **mọi đường dẫn khác rơi vào Dashboard**.
Hai hệ quả bắt buộc phải biết trước khi gọi:

- **`<base>/health` chạm Dashboard, không chạm API.** Nó có thể trả `200` trong khi API đã
  chết. Health của API là **`<base>/api/health`**.
- **`<base>/docs` (Swagger Sprint 2) hiện không tới API** trên host này: Caddy chỉ route
  `/docs/oauth2-redirect`, không route `/docs`, nên `<base>/docs` rơi vào Dashboard. Swagger v1
  tại `<base>/v1/docs` **không** bị ảnh hưởng. Muốn Swagger Sprint 2 hoạt động qua hostname
  công khai thì phải thêm route trong `Caddyfile`.

`render.yaml`, `scripts/build_render_demo_artifacts.py` và
`tests/deployment/test_render_demo_artifacts.py` **vẫn còn trong repo**: đó là đường demo
Render của Sprint 2, giữ lại như hồ sơ cũ. **Không dùng URL `*.onrender.com` để tích hợp hay
nghiệm thu** — tài liệu này không xác nhận trạng thái của bản demo đó.

`/v1/openapi.json` phục vụ đúng nội dung contract canonical: file YAML được parse
và trả ở dạng JSON, không thêm, bớt hay sửa trường nào — kể cả `servers` và
`info.version`. Vận chuyển khác nhau (YAML trên đĩa, JSON trên đường truyền)
nhưng tài liệu là một, đúng bằng file mà Team C và Prism cùng đọc.

`servers` khai URL tương đối `/`, nên nút "Try it out" của Swagger UI luôn gọi về
đúng origin đang phục vụ tài liệu, dù đó là runtime hosted, runtime local hay mock.

`/docs` và `/openapi.json` là tài liệu của Customer Insight API Sprint 2 và không
chứa route v1. Đây là hai contract tách biệt, không phải hai phiên bản của cùng một
tài liệu. **Điều đó chỉ đúng khi gọi thẳng vào API** — runtime local, hoặc container
API qua cổng nội bộ. Trên hostname công khai hiện hành, Caddy chỉ route
`/openapi.json` sang API; **`/docs` rơi vào Dashboard** và không phục vụ Swagger nào
(mục 1). Đừng thử `<base>/docs` trên host công khai rồi kết luận Swagger hỏng.

## Runtime authentication

Runtime data calls tới `/v1/customer/{id}/...` yêu cầu header `X-API-Key` với giá
trị của secret `CUSTOMER_INTELLIGENCE_API_KEY` được cấu hình riêng cho API Team B.
Không dùng `TEAM_A_API_KEY` và không dùng Bearer token. `/health`, `/v1/docs` và
`/v1/openapi.json` là các đường dẫn public để health probe và discovery hoạt động.

Thiếu hoặc sai key của client trả `401 API_KEY_INVALID`. Runtime thiếu hoặc để
blank `CUSTOMER_INTELLIGENCE_API_KEY` trả `503 API_AUTH_NOT_CONFIGURED`.

## 2. Ba endpoint v1

| Endpoint | Nội dung | Team C |
|---|---|---|
| `GET /v1/customer/{id}/summary` | Profile rút gọn, segment, score, favorite hotel, `last_booking_date`, `primary_recommendation` | **Bắt buộc** |
| `GET /v1/customer/{id}/recommendation` | Chính xác một recommendation, `rank = 1`, kèm evidence | **Bắt buộc** |
| `GET /v1/customer/{id}/insight` | Profile, features, segment và score đầy đủ | Không bắt buộc đợt đầu |

AI Concierge tích hợp `summary` và `recommendation`. `insight` là route v1 mở
rộng cho consumer khác.

Cả ba route đều phân giải customer qua **cùng một đường**: Source Snapshot, rồi
Score Dataset, rồi Recommendation Dataset. Đây là coupling **chủ đích** để ba route
giữ snapshot nhất quán. `insight` không đưa recommendation vào `data`, nhưng vẫn
yêu cầu Recommendation Dataset có dòng của customer đó, và
`as_of_date`/`data_version`/`rule_version` của nó lấy từ Recommendation Snapshot.
Nghĩa là `insight` **không** khả dụng sớm hơn hai route kia.

## 3. Định danh customer

`{id}` phải khớp `^[1-9][0-9]*$`: số nguyên dương, không dấu cộng, không khoảng
trắng, không số 0 đứng đầu. Mọi giá trị khác trả `400 INVALID_CUSTOMER_ID` trước
khi hệ thống tra cứu bất kỳ dataset nào.

Đường dẫn rỗng (`/v1/customer//summary`) không thuộc contract v1: nó là routing
miss của framework và trả `404` ngoài envelope v1.

## 4. Envelope

Mọi response của **ba data endpoint** `/v1/customer/{id}/...` dùng chung ba khoá
`data`, `meta`, `error`. Hai route tài liệu `/v1/openapi.json` và `/v1/docs` nằm
ngoài envelope này: chúng phục vụ đặc tả và trang Swagger, không mang snapshot
nên không có `meta`.

Thành công: `data` mang nội dung, `error` là `null`.

```json
{
  "data": { "customer_id": 1, "display_name": "Demo Customer 001" },
  "meta": {
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "rule_version": "1.0",
    "request_id": "0d2b0d5e-0d97-44a4-b65a-4795fc610e84"
  },
  "error": null
}
```

Lỗi: `data` là `null`, `error` mang `code`, `message`, `request_id` và
`customer_id` nếu xác định được.

```json
{
  "data": null,
  "meta": {
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "rule_version": null,
    "request_id": "26cf6edb-4ed3-44e5-a1e5-9db015f50808"
  },
  "error": {
    "code": "INVALID_CUSTOMER_ID",
    "message": "Customer id must be a positive integer.",
    "request_id": "26cf6edb-4ed3-44e5-a1e5-9db015f50808"
  }
}
```

`meta` bắt buộc đủ bốn trường `as_of_date`, `data_version`, `rule_version`,
`request_id` trên **mọi** response của ba endpoint này, kể cả response lỗi. `request_id` trong `meta`
và trong `error` là cùng một giá trị của cùng một request; dùng nó khi báo lỗi để
đối chiếu log.

Trên response lỗi, `meta` là giá trị best-effort đọc được tại thời điểm đó, nên
`rule_version` có thể là `null` khi Recommendation Dataset chưa sẵn sàng.

## 5. Ngữ nghĩa version

| Trường | Ý nghĩa |
|---|---|
| `meta.as_of_date` | Mốc ngày nghiệp vụ của snapshot đang phục vụ |
| `meta.data_version` | Version dataset nguồn |
| `meta.rule_version` | Version ruleset recommendation đang hoạt động |
| `segment.rule_version` | Version rule **segmentation**, được phép khác `meta.rule_version` |

Hai `rule_version` là hai không gian version khác nhau. Client không được giả
định chúng bằng nhau.

`meta` là nguồn canonical cho metadata response. Khi data schema có lặp
`as_of_date`, `data_version` hoặc `rule_version`, các giá trị đó phải khớp `meta`.
Nếu lệch, consumer không render response như thành công; giữ `request_id` và báo
Team B.

## 6. Error code

Enum đóng, đúng sáu giá trị. Client phân nhánh theo `code`, không theo `message`
- `message` là văn bản tự do và có thể đổi.

| HTTP | `code` | Nghĩa | Client nên làm gì |
|---|---|---|---|
| `400` | `INVALID_CUSTOMER_ID` | `{id}` không khớp `^[1-9][0-9]*$` | Sửa request. Không retry |
| `404` | `CUSTOMER_NOT_FOUND` | Customer không có trong Source Snapshot, hoặc đã bị quarantine | Không retry |
| `409` | `DATA_NOT_READY` | Dataset cần thiết chưa được cấu hình hoặc chưa publish | Xem mục 7 |
| `500` | `INTERNAL_ERROR` | Artifact hỏng, sai checksum/lineage, hoặc giá trị ngoài enum contract | Không retry. Báo `request_id` cho Team B |
| `401` | `API_KEY_INVALID` | Header `X-API-Key` thiếu hoặc không khớp | Nạp key đúng. Không retry |
| `503` | `API_AUTH_NOT_CONFIGURED` | Runtime chưa được cấu hình inbound key | Sửa deployment. Không retry |

Retry: không retry `400`, `401`, `404`, `409`, `500` hay `503
API_AUTH_NOT_CONFIGURED` - không trạng thái nào trong số đó tự khỏi khi gọi lại.
Chỉ retry lỗi kết nối và `502/503/504` nếu đó là gateway/deployment error ngoài
application contract, không phải response application, tối đa 2 lần. Timeout client
runtime bình thường là 5 giây.

## 7. `409 DATA_NOT_READY`

`409` nghĩa là request hợp lệ và customer hợp lệ, nhưng dữ liệu cần để trả lời
chưa có. Ba nguyên nhân:

1. Recommendation Dataset chưa được cấu hình (`RECOMMENDATION_DATASET_RUN_ID`
   chưa đặt).
2. Artifact đã cấu hình nhưng **chưa publish** — file chưa tồn tại ở vị trí khai báo.
3. Customer hợp lệ nhưng chưa có dòng trong dataset của run đang phục vụ.

Artifact **tồn tại nhưng không đọc được** không thuộc nhóm này: JSON hỏng, report
thiếu trường, sai checksum hoặc lệch lineage đều là `500`, không phải `409`.

Đây là **trạng thái hợp lệ đã được document**, không phải sự cố khi một runtime
chưa publish dataset. Runtime EC2 đang phục vụ một snapshot đã publish, nên ba route
v1 trả `200` với customer có trong snapshot đó — receipt Gate 4 gần nhất
(`docs/ops/evidence/hosted-smoke-20260826T051104Z/`) ghi cả ba là `200`. `409` vẫn là
response đúng cho một deployment thiếu artifact, và Gate 5
(`docs/ops/evidence/isolated-readiness-20260826T041629Z/`) đã kiểm chính trạng thái đó.

Phân biệt với `500`: `409` là "chưa có dữ liệu", `500` là "có dữ liệu nhưng
không tin được". Client không được gộp hai trạng thái này.

`insight` cũng trả `409` trong cả ba trường hợp trên: nó dùng chung đường phân
giải với hai route kia và vẫn cần dòng recommendation của customer (xem mục 2).

## 8. PII boundary

API v1 không trả email, số điện thoại hay ngày sinh đầy đủ. `Profile` của v1 chỉ
có `customer_id` và `display_name`. Consumer không được suy ra hay ghép thêm
thuộc tính định danh từ nguồn khác rồi gắn vào payload v1.

Ví dụ trong tài liệu này và trong contract canonical dùng dữ liệu synthetic. Không
dùng dữ liệu khách hàng thật của Team A trong tài liệu, ticket hay ảnh chụp màn
hình khi báo lỗi - gửi `request_id` thay cho payload. Không log `display_name`
trong log, trace hoặc ticket; khi đối soát chỉ gửi `customer_id`, `request_id`,
HTTP status/error code, thời điểm và version.

`display_name` chỉ được render qua UI structured field. Team C không đưa field này
vào prompt, `ToolResult`, model trace, log hoặc ticket. Việc redaction và retention
cho bất kỳ model path nào được phê duyệt trong tương lai cần Data/Platform Owner approval.

## 9. Authentication

Runtime v1 yêu cầu `X-API-Key` trên mọi data route. API đọc secret
`CUSTOMER_INTELLIGENCE_API_KEY` từ môi trường runtime; giá trị này là inbound key
cho Team C -> Team B và độc lập với credential `TEAM_A_API_KEY` dùng cho Team B ->
Team A. Contract canonical khai báo scheme này để Swagger và consumer cùng nhận
biết boundary.

Prism mock có thể không enforce key để hỗ trợ contract-first development, nhưng
Postman collection vẫn gửi `X-API-Key: {{customerIntelligenceApiKey}}` và runtime
hosted luôn kiểm tra key. Khi server chưa cấu hình secret, mọi data route fail
closed bằng `503 API_AUTH_NOT_CONFIGURED`; thiếu hoặc sai client key trả
`401 API_KEY_INVALID`.

## 10. Ví dụ gọi

Thay `<customer_id>` bằng một ID **có trong snapshot đang được phục vụ**. Receipt
Gate 4 ghi ba route v1 trả `200` nhưng **cố ý không ghi ID nào** đã dùng, nên tài liệu
này cũng không nêu một ID cụ thể; lấy ID từ snapshot đã publish, đừng đoán.

Runtime EC2 **không có cold start kiểu Render Free**, nên giữ timeout client bình thường
(**5 giây**). Vẫn **không có SLA**: một EC2 duy nhất, mỗi service một container, không replica,
không failover. Lần gọi đầu ngay sau khi container được dựng lại có thể chậm hơn vì runtime
đọc lại published pointer và kiểm cache; artifact chỉ được tải lại khi pointer hoặc digest đổi.

`--max-time 90` **chỉ dùng cho operational smoke hoặc manual probe**, không áp dụng cho timeout
client production. Đây là ranh giới đã được duyệt và vẫn giữ nguyên; lý do ban đầu là cold start
của Render Free, điều không còn đúng với EC2 — muốn siết lại con số này thì cần Lead chốt, không
tự sửa trong tài liệu.

### 10.1. Bash

```bash
export BASE_URL="https://customer-intelligence.duckdns.org"
export CUSTOMER_ID="<customer_id>"
read -r -s CUSTOMER_INTELLIGENCE_API_KEY
export CUSTOMER_INTELLIGENCE_API_KEY

curl -s -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" "$BASE_URL/v1/customer/$CUSTOMER_ID/summary"
curl -s -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" "$BASE_URL/v1/customer/$CUSTOMER_ID/recommendation"
curl -s -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" "$BASE_URL/v1/customer/$CUSTOMER_ID/insight"
```

### 10.2. PowerShell

Dùng `curl.exe` chứ không phải `curl`: trong PowerShell, `curl` là alias của
`Invoke-WebRequest` và nhận cú pháp khác.

```powershell
$baseUrl = "https://customer-intelligence.duckdns.org"
$customerId = "<customer_id>"
$apiKey = Read-Host "CUSTOMER_INTELLIGENCE_API_KEY"

curl.exe -i -H "X-API-Key: $apiKey" "$baseUrl/v1/customer/$customerId/summary"
curl.exe -i -H "X-API-Key: $apiKey" "$baseUrl/v1/customer/$customerId/recommendation"
curl.exe -i -H "X-API-Key: $apiKey" "$baseUrl/v1/customer/$customerId/insight"
```

`Invoke-RestMethod` cũng gọi được, nhưng trên Windows PowerShell 5.1 nó **ném lỗi
kết thúc** với mọi status `4xx`/`5xx` và không trả body ra biến, nên không đọc
được `error.code` — đúng thứ cần khi debug. Nếu muốn dùng, phải bọc `try/catch`
và đọc stream từ `$_.Exception.Response`. Với mục đích đọc envelope lỗi,
`curl.exe` đơn giản hơn.

### 10.3. Hai nhánh lỗi kiểm chứng được ngay

Không phụ thuộc Recommendation Dataset, nên chạy được kể cả khi runtime đang `409`.

**Chỉ nhánh `400` là xác định tuyệt đối:** `abc` sai định dạng nên luôn trả
`400 INVALID_CUSTOMER_ID`, không phụ thuộc dữ liệu.

Nhánh `404` thì **có điều kiện**: nó chỉ đúng khi ID được gọi thật sự **không có** trong
snapshot đang phục vụ. Receipt Gate 4 **không ghi customer ID nào**, và snapshot live đổi
sau mỗi lần publish, nên tài liệu này không nêu một con số cụ thể. Thay
`<known_absent_customer_id>` bằng một ID **đã xác nhận là vắng mặt** trong snapshot hiện
tại — xác nhận trước khi kỳ vọng `404`, đừng đoán một số lớn.

```bash
curl -s -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" "$BASE_URL/v1/customer/abc/summary"
curl -s -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" "$BASE_URL/v1/customer/<known_absent_customer_id>/summary"
```

```powershell
curl.exe -i -H "X-API-Key: $apiKey" "$baseUrl/v1/customer/abc/summary"
curl.exe -i -H "X-API-Key: $apiKey" "$baseUrl/v1/customer/<known_absent_customer_id>/summary"
```

Lệnh thứ nhất trả `400 INVALID_CUSTOMER_ID` trong mọi trường hợp. Lệnh thứ hai trả
`404 CUSTOMER_NOT_FOUND` **nếu** ID đã được xác nhận vắng mặt; nếu ID đó lại có trong
snapshot thì response đúng là `200` hoặc `409`, và đó không phải lỗi runtime.

## 11. Giới hạn hiện tại

- Runtime EC2 phục vụ artifact đã publish của một lần chạy thật, **không** còn là
  artifact synthetic của Render demo.
- **Chưa có nghiệm thu từ Team C.** Receipt Gate 4 tự ghi rõ nó không phải Team C
  acceptance evidence và không chứng minh consumer bên ngoài đã gọi API: request xuất
  phát từ chính container API, chỉ đi vòng qua hostname HTTPS công khai. Đừng trích nó
  làm bằng chứng tích hợp.
- Điều Gate 4 có chứng minh: `/api/health` và ba route v1 trả `200` qua hostname công
  khai, với snapshot `as_of_date = 2026-08-26`, `data_version = sprint1`,
  `rule_version = 1.0`. Receipt **không** ghi customer ID đã dùng và **không** ghi
  `source_run_id`.
- Trạng thái chưa publish (`409 DATA_NOT_READY`) đã được kiểm riêng ở Gate 5, không
  phải suy đoán.
- Contract canonical nằm ngoài `src/` nên **không** được đóng gói vào wheel. Đây
  là lựa chọn có chủ đích để không tạo nguồn schema thứ hai. Xem mục 12 về cách
  chỉ định vị trí file khi triển khai.

## 12. Triển khai: chỉ định contract canonical

Runtime phục vụ `/v1/openapi.json` từ đúng một file. Có hai cách xác định vị trí,
theo thứ tự ưu tiên:

| Cách | Dùng khi |
|---|---|
| Biến môi trường `CANONICAL_CONTRACT_PATH` | **Bắt buộc** với image đóng gói. Deploy mount hoặc copy `team-c-api-contract/openapi.yaml` vào một vị trí cố định rồi trỏ biến này tới đó, ví dụ `/app/contracts/openapi.yaml` |
| Tìm ngược lên cây repository | Làm việc local và editable install (`pip install -e`) |

Image production đi đường thứ nhất: `docker-compose.production.yml` đặt
`CANONICAL_CONTRACT_PATH=/app/team-c-api-contract/openapi.yaml` cho **cả ba** service dùng
image này — API, Dashboard và pipeline.

Đường Render cũ đặt `RECOMMENDATION_DATASET_RUN_ID=render-demo-recommendation-v1` và tạo
artifact trong `deploy/render/demo_artifacts` trước khi Uvicorn khởi động. Cấu hình đó vẫn
còn trong repo nhưng **không** mô tả runtime hiện hành.

`CANONICAL_CONTRACT_PATH` trỏ tới file không tồn tại là **lỗi**, trả
`500 CANONICAL_CONTRACT_UNAVAILABLE`. Runtime **không** âm thầm quay về cơ chế tìm
file: phục vụ một tài liệu khác với tài liệu mà deployment đã chỉ định sẽ không
phân biệt được với thành công, đúng thứ mà cấu hình này sinh ra để loại bỏ.

Không sao chép nội dung contract sang nơi khác rồi sửa. File được mount phải là
bản sao đúng của `team-c-api-contract/openapi.yaml`.

## 13. Tài liệu liên quan

- [Contract canonical](../../../team-c-api-contract/openapi.yaml)
- [Guide Prism mock](../../../team-c-api-contract/README.md)
- [S3-ANL-01 đặc tả API v1](customer_intelligence_api_v1_draft.md)
- [S3-ANL-02 runtime](customer_intelligence_API_v1.0.md)
- [S3-INT-01 đối chiếu contract Team C](../vuong020304/team_c_api_contract_alignment.md)
