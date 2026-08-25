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
| Base URL hosted demo | `https://customer-intelligence-api-demo-lufj.onrender.com` |
| Swagger UI v1 | `<base>/v1/docs` |
| OpenAPI v1 (JSON) | `<base>/v1/openapi.json` |
| Swagger Sprint 2 (không phải v1) | `<base>/docs`, `<base>/openapi.json` |

`render.yaml` và `scripts/build_render_demo_artifacts.py` cấu hình Render demo để
build Recommendation Dataset cùng source/score snapshot, đặt
`RECOMMENDATION_DATASET_RUN_ID=render-demo-recommendation-v1`, rồi phục vụ hai
đường dẫn này từ app v1. Hosted smoke test hiện đã xác nhận hai đường dẫn tài liệu
hoạt động.

`/v1/openapi.json` phục vụ đúng nội dung contract canonical: file YAML được parse
và trả ở dạng JSON, không thêm, bớt hay sửa trường nào — kể cả `servers` và
`info.version`. Vận chuyển khác nhau (YAML trên đĩa, JSON trên đường truyền)
nhưng tài liệu là một, đúng bằng file mà Team C và Prism cùng đọc.

`servers` khai URL tương đối `/`, nên nút "Try it out" của Swagger UI luôn gọi về
đúng origin đang phục vụ tài liệu, dù đó là hosted demo, runtime local hay mock.

`/docs` và `/openapi.json` vẫn là Swagger của Customer Insight API Sprint 2 và
không chứa route v1. Đây là hai contract tách biệt, không phải hai phiên bản của
cùng một tài liệu.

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
chưa publish dataset. Render demo được build với Recommendation Dataset synthetic;
customer fixture `1` hiện trả `200` trên hosted URL. `409` vẫn là response đúng
cho một deployment thiếu artifact.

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

Dùng customer fixture `1`; hosted smoke test đã xác nhận ba route v1 trả `200`.

Hạ tầng Render Free có **cold start**: request đầu tiên sau một thời gian không
dùng có thể mất vài chục giây hoặc timeout. Dùng `--max-time 90` chỉ dùng cho smoke
test/warm-up demo, không áp dụng cho client production; client runtime bình thường
giữ timeout 5 giây. Demo không có SLA.

### 10.1. Bash

```bash
export BASE_URL="https://customer-intelligence-api-demo-lufj.onrender.com"
read -r -s CUSTOMER_INTELLIGENCE_API_KEY
export CUSTOMER_INTELLIGENCE_API_KEY

curl -s -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" "$BASE_URL/v1/customer/1/summary"
curl -s -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" "$BASE_URL/v1/customer/1/recommendation"
curl -s -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" "$BASE_URL/v1/customer/1/insight"
```

### 10.2. PowerShell

Dùng `curl.exe` chứ không phải `curl`: trong PowerShell, `curl` là alias của
`Invoke-WebRequest` và nhận cú pháp khác.

```powershell
$baseUrl = "https://customer-intelligence-api-demo-lufj.onrender.com"
$apiKey = Read-Host "CUSTOMER_INTELLIGENCE_API_KEY"

curl.exe -i -H "X-API-Key: $apiKey" "$baseUrl/v1/customer/1/summary"
curl.exe -i -H "X-API-Key: $apiKey" "$baseUrl/v1/customer/1/recommendation"
curl.exe -i -H "X-API-Key: $apiKey" "$baseUrl/v1/customer/1/insight"
```

`Invoke-RestMethod` cũng gọi được, nhưng trên Windows PowerShell 5.1 nó **ném lỗi
kết thúc** với mọi status `4xx`/`5xx` và không trả body ra biến, nên không đọc
được `error.code` — đúng thứ cần khi debug. Nếu muốn dùng, phải bọc `try/catch`
và đọc stream từ `$_.Exception.Response`. Với mục đích đọc envelope lỗi,
`curl.exe` đơn giản hơn.

### 10.3. Hai nhánh lỗi kiểm chứng được ngay

Không phụ thuộc Recommendation Dataset, nên chạy được kể cả khi demo đang `409`:

```bash
curl -s -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" "$BASE_URL/v1/customer/abc/summary"
curl -s -i -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" "$BASE_URL/v1/customer/999999/summary"
```

```powershell
curl.exe -i -H "X-API-Key: $apiKey" "$baseUrl/v1/customer/abc/summary"
curl.exe -i -H "X-API-Key: $apiKey" "$baseUrl/v1/customer/999999/summary"
```

Lệnh thứ nhất trả `400 INVALID_CUSTOMER_ID`, lệnh thứ hai trả
`404 CUSTOMER_NOT_FOUND`.

## 11. Giới hạn hiện tại

- Hosted demo phục vụ artifact synthetic, không phải dữ liệu khách hàng thật.
- Render demo build đã bao gồm Recommendation Dataset và cấu hình run ID cho v1.
- `S3-ANL-02` (runtime v1) và `S3-ANL-03` (Swagger/API Guide) đã được nghiệm thu
  qua hosted smoke test: `/v1/docs`, `/v1/openapi.json` và ba route với fixture `1`
  trả đúng status.
- Contract canonical nằm ngoài `src/` nên **không** được đóng gói vào wheel. Đây
  là lựa chọn có chủ đích để không tạo nguồn schema thứ hai. Xem mục 12 về cách
  chỉ định vị trí file khi triển khai.

## 12. Triển khai: chỉ định contract canonical

Runtime phục vụ `/v1/openapi.json` từ đúng một file. Có hai cách xác định vị trí,
theo thứ tự ưu tiên:

| Cách | Dùng khi |
|---|---|
| Biến môi trường `CANONICAL_CONTRACT_PATH` | **Bắt buộc** với image đóng gói. Deploy mount hoặc copy `team-c-api-contract/openapi.yaml` vào một vị trí cố định rồi trỏ biến này tới đó, ví dụ `/app/contracts/openapi.yaml` |
| Tìm ngược lên cây repository | Làm việc local và editable install (`pip install -e`), là cách build Render hiện dùng |

Render demo cũng đặt `RECOMMENDATION_DATASET_RUN_ID=render-demo-recommendation-v1`;
build command tạo artifact tương ứng trong `deploy/render/demo_artifacts` trước
khi Uvicorn khởi động.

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
