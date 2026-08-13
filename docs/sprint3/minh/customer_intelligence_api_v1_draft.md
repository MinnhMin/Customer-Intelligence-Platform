# S3-ANL-01 — Customer Intelligence API v1 Specification (DRAFT)

| Trường | Giá trị |
|---|---|
| **Task** | `S3-ANL-01` — Đặc tả endpoint summary, insight và recommendation có version |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Reviewer bắt buộc** | Cao Đặng Quốc Vương (ngữ nghĩa response, explanation, rule/fallback); Team C (client contract, envelope, error handling) |
| **Trạng thái** | `DRAFT — CHỜ REVIEW` (không tự đánh dấu DONE) |
| **Spec version** | `sprint3-customer-intelligence-api-v1-draft` |
| **OpenAPI draft** | [customer_intelligence_api_v1_draft.yaml](customer_intelligence_api_v1_draft.yaml) (`info.version = 1.0.0-draft`) |
| **Contract gaps** | [customer_intelligence_api_contract_gaps_draft.md](customer_intelligence_api_contract_gaps_draft.md) |
| **Phụ thuộc** | `S3-INT-01` (chốt contract với Team C), `S3-C360-01`, `S3-C360-02`, Customer Insight API Sprint 2 (`S2-ANL-01`/`S2-ANL-02`), Customer Score Dataset (`S2-DATA-03`) |
| **Được triển khai bởi** | `S3-ANL-02` (runtime + error handling), `S3-ANL-03` (Swagger + API Guide) |

> ### Phạm vi của tài liệu này
> Đây là **contract draft** để Team C và Vương review trước khi implement.
> Tài liệu **không** triển khai route/API runtime, **không** sửa Business Rule,
> scoring pipeline hay Recommendation Pipeline, và **không** sửa
> `team-c-api-contract/openapi.yaml` (bộ mock preview của Team C).
> Nguồn chuẩn của rule, precedence và fallback là `S3-C360-02`
> ([recommendation_rule_schema.md](../vuong020304/recommendation_rule_schema.md) +
> [recommendation_rules_v1.yaml](../vuong020304/recommendation_rules_v1.yaml)).

---

## 1. Mục tiêu và phạm vi

Đặc tả ba endpoint public có version của Customer Intelligence Platform v1.0 để
Team C (AI Concierge) và consumer nội bộ (Marketing, CRM, Dashboard) tra cứu
summary, insight và recommendation của một customer trên **cùng một snapshot đã
publish (bản dữ liệu chốt tại `as_of_date`)**.

> **Snapshot** trong toàn bộ tài liệu này = *snapshot đã publish*: bản dữ liệu đã
> chốt tại một `as_of_date`, gồm Customer Profile, Customer Feature Dataset,
> Customer Score Dataset và Recommendation Dataset của cùng lần phát hành. API
> phục vụ dữ liệu từ snapshot đã publish, không tính lại số liệu theo thời gian
> thực. Từ đây trở đi tài liệu dùng ngắn gọn là "snapshot".

**Ba endpoint v1:**

1. `GET /v1/customer/{id}/summary`
2. `GET /v1/customer/{id}/insight`
3. `GET /v1/customer/{id}/recommendation`

**Ánh xạ tới route logic không version của Sprint Book:**

| Route logic (Sprint Book) | Public route v1.0 |
|---|---|
| `GET /customer/{id}/summary` | `GET /v1/customer/{id}/summary` |
| `GET /customer/{id}/insight` | `GET /v1/customer/{id}/insight` |
| `GET /customer/{id}/recommendation` | `GET /v1/customer/{id}/recommendation` |

**Ngoài phạm vi tài liệu này:** implementation runtime (`S3-ANL-02`), Swagger
publish + API Guide (`S3-ANL-03`), Dashboard (`S3-ANL-04`), Rule Processor
(`S3-DATA-01`), Recommendation Pipeline/Dataset (`S3-DATA-02`), authentication
contract (chờ Team A), rate limit và pagination.

---

## 2. Versioning và base path

### 2.1. Base path

- Public route v1 dùng tiền tố **`/v1`**: `/v1/customer/{id}/...`.
- **Cách ghép URL (dành cho client Team C):** tiền tố `/v1` nằm trong *path*, nên
  `servers.url` trong OpenAPI **không** được chứa `/v1`. URL đầy đủ = host +
  path:

  ```text
  host:  http://localhost:8000
  path:  /v1/customer/1001/summary
  URL:   http://localhost:8000/v1/customer/1001/summary
  ```

  Nếu client tự nối thêm `/v1` vào base URL đã có `/v1` sẽ tạo ra
  `/v1/v1/customer/...` và nhận `404` ở tầng routing, không phải
  `404 CUSTOMER_NOT_FOUND` của contract.
- Bốn endpoint Sprint 2 (`/customer/{id}/profile`, `/segment`, `/score`,
  `/segments`) là **contract nội bộ không version** và **không** nằm trong v1.
  v1 không tự động thay thế chúng; chính sách coexistence/deprecation là điểm mở
  `OPEN-11` (§11).
- `info.version` của OpenAPI (`1.0.0-draft`) mô tả **phiên bản tài liệu**, khác
  với base path `/v1` (phiên bản contract) và khác với `data_version` /
  `rule_version` / `formula_version` (phiên bản **dữ liệu và rule**).

### 2.2. Ba trục version độc lập

| Trục | Field | Ý nghĩa | Ai bump |
|---|---|---|---|
| Contract API | base path `/v1` | Shape của request/response | `S3-ANL-01` + Team C |
| Dữ liệu | `data_version`, `as_of_date` | Snapshot nguồn Sprint 1/2 | Pipeline dữ liệu |
| Rule/công thức | `rule_version` (ruleset recommendation), `segment.rule_version` (segmentation), `formula_version` (score) | Business rule đang active | `S3-C360-02` / `S2-DOC-02` / `S2-DOC-03` |

**Bump `data_version`, `rule_version` hay `formula_version` KHÔNG tạo API version
mới.** Consumer phải đọc các field này từ response, không hard-code.

### 2.3. Quy tắc tương thích trong `/v1`

**Thay đổi tương thích ngược (giữ nguyên `/v1`):**

- Thêm endpoint mới dưới `/v1`.
- Thêm **optional** response field mới (kể cả field lồng bên trong `data`).
- Thêm example, mô tả, tag; nới lỏng validation của request.
- Thêm optional query parameter có default giữ nguyên hành vi hiện tại.
- Chuyển một field từ `PROPOSED` sang chính thức **dưới dạng optional**.

**Thay đổi phá vỡ tương thích (bắt buộc tạo `/v2`):**

- Xóa hoặc đổi tên field; đổi kiểu dữ liệu.
- Đổi thang đo hoặc đơn vị của một field đang có (ví dụ `customer_score` từ
  `0..100` sang `3..15`).
- Đổi `required` / `nullable` của field đang có theo hướng chặt hơn.
- Đổi ngữ nghĩa của field đang có mà không đổi tên (ví dụ `rule_version` chuyển
  từ ruleset recommendation sang rule segmentation).
- Đổi shape của envelope (`success` / `message` / `request_id` / `data`).
- Đổi ánh xạ HTTP status ↔ tình huống nghiệp vụ, hoặc đổi ý nghĩa của một
  `error.code` đang có.
- Đổi path, method hoặc quy tắc validation `{id}`.

**Vùng xám — phải review trước khi phát hành, không tự quyết:**

- Thêm giá trị mới vào enum đang có (`segment.code`, `evidence.outcome`,
  `error.code`). Consumer contract: gặp giá trị enum lạ thì hiển thị an toàn/bỏ
  qua, **không** crash. Nếu Team C dùng schema đóng
  (`additionalProperties: false` hoặc enum strict), việc mở enum là **breaking**
  với client đó → xử lý như `/v2` hoặc phải thỏa thuận trước.
- Thêm error code mới cho một tình huống trước đây rơi vào `INTERNAL_ERROR`.

### 2.4. Khi nào tạo API version mới

Tạo `/v2` khi có **bất kỳ** điều nào sau:

1. Có ít nhất một thay đổi thuộc nhóm "phá vỡ tương thích" ở §2.3.
2. Score đổi thang/công thức theo cách làm field hiện tại sai ngữ nghĩa (không
   chỉ là bump `formula_version`), ví dụ khi Engagement được bật và
   `score_basis` không còn là `RFM_ONLY`.
3. Ruleset recommendation mở operator/field mới làm `evidence` đổi cấu trúc bắt
   buộc (`S3-C360-02` §6 coi đây là thay đổi contract).
4. Envelope hoặc error contract thay đổi sau khi Team C đã tích hợp.

`/v1` và `/v2` phải chạy song song trong thời gian chuyển tiếp đã thỏa thuận với
Team C; không được đổi `/v1` tại chỗ rồi thông báo sau.

---

## 3. Quy ước chung (áp dụng cho cả ba endpoint)

### 3.1. Path parameter `{id}` và validation

| Tham số | Vị trí | Kiểu | Ràng buộc | Lỗi nếu vi phạm |
|---|---|---|---|---|
| `id` | path | integer | **Canonical positive integer** (`>= 1`) | `400 INVALID_CUSTOMER_ID` |

Quy tắc chốt:

- Hợp lệ: chuỗi chỉ gồm chữ số ASCII, giá trị `>= 1`, không có dấu `+`/`-`,
  không có số `0` đứng đầu (`007` là **không** canonical), không thập phân,
  không khoảng trắng, không ký tự Unicode digit ngoài ASCII.
- Ví dụ `400`: `abc`, `-3`, `0`, `1.5`, `1e3`, `007`, `" 12"`, `١٢`.
- `id` **hợp lệ về định dạng nhưng không tồn tại** trong snapshot đang phục vụ →
  `404 CUSTOMER_NOT_FOUND`. Không dùng `400` cho trường hợp này và ngược lại.
- `customer_id` là khóa canonical (`S1-C360-02`); **không** tra cứu bằng
  email/phone.
- Customer bị pre-validation quarantine không có row hợp lệ → `404` (giữ nguyên
  quy tắc Sprint 2 §9), **không** ép vào `Potential`, **không** trả score giả.

### 3.2. Response envelope thành công (ĐỀ XUẤT — cần review)

```json
{
  "success": true,
  "message": "Customer summary retrieved.",
  "request_id": "req-2026-07-23-0000000000000001",
  "data": { }
}
```

| Field | Kiểu | Bắt buộc | Ý nghĩa |
|---|---|---|---|
| `success` | boolean | Có | `true` ở mọi response `200`; `false` ở mọi response lỗi |
| `message` | string | Có | Thông điệp trung tính; **không** chứa PII, stack trace hay chi tiết nội bộ |
| `request_id` | string | Có | Định danh request để đối soát log Team B ↔ Team C; có mặt ở **cả** success và error |
| `data` | object \| null | Có | Payload nghiệp vụ khi `200`; **luôn `null`** khi lỗi |

> **Điểm cần Vương và Team C chốt (`OPEN-01`):** đây là **draft**. API Sprint 2
> đang chạy dùng envelope `data` / `meta` / `error`
> ([customer_insight_api_spec.md](../../sprint2/minh/customer_insight_api_spec.md) §2.3),
> còn mock Team C dùng `success` / `message` / `data`. Bản draft này chọn
> `success/message/data` để giữ tương thích với client Team C đã build theo mock,
> nhưng **chưa** phải quyết định cuối cùng: nếu chọn hợp nhất về `data/meta/error`
> thì Team C phải sửa client, còn nếu giữ `success/message/data` thì API Sprint 2
> tồn tại song song với hai envelope khác nhau. Xem `GAP-01`.

### 3.3. Vị trí của metadata

Đây là quyết định draft cần review, ghi rõ để không mơ hồ khi implement:

| Metadata | Vị trí | Có ở endpoint | Ghi chú |
|---|---|---|---|
| `request_id` | **envelope, cấp cao nhất** | Cả 3, cả success lẫn error | Thuộc về *request*, không thuộc về snapshot dữ liệu. Không nằm trong `data` để error (có `data = null`) vẫn có `request_id` |
| `as_of_date` | `data.as_of_date` | Cả 3 | Ngày chốt snapshot; giống nhau giữa 3 endpoint cho cùng customer |
| `data_version` | `data.data_version` | Cả 3 | Phiên bản dữ liệu/contract nguồn |
| `formula_version` | `data.score.formula_version` | summary, insight | Đi kèm khối score vì chỉ mô tả cách tính score |
| `rule_version` (recommendation) | `data.rule_version` **và** `data.recommendations[].rule_version` / `data.primary_recommendation.rule_version` | summary, recommendation | **Luôn** là `version` của ruleset recommendation đang active (`S3-C360-02`) |
| `rule_version` (segmentation) | `data.segment.rule_version` | Cả 3 (trong `evidence` với recommendation) | Phiên bản rule **segmentation** của Sprint 2 |

Ba quy tắc bắt buộc:

1. **`data.rule_version` ở cấp `data` luôn có nghĩa là ruleset recommendation.**
   Không bao giờ đặt rule version của segmentation vào field này.
2. `/insight` **không** có `data.rule_version` cấp `data` (endpoint này không trả
   recommendation); phiên bản rule của nó nằm ở `data.segment.rule_version` và
   `data.score.formula_version`. Đây là lựa chọn draft để tránh một field cùng
   tên mang hai nghĩa khác nhau giữa các endpoint — xem `OPEN-06`.
3. Metadata **không** được đặt song song ở hai nơi với hai giá trị khác nhau;
   khi trùng field (ví dụ `data.rule_version` và
   `data.recommendations[].rule_version`) thì hai giá trị phải bằng nhau.

### 3.4. Nhất quán snapshot giữa ba endpoint

Với cùng `customer_id` và cùng thời điểm phục vụ:

- `as_of_date` và `data_version` phải **giống nhau** ở cả ba endpoint.
- `customer_score` ở `/summary` (`data.score.customer_score`) phải bằng
  `customer_score` ở `/insight` (`data.score.customer_score`) và bằng
  `evidence.customer_score` ở `/recommendation`.
- `segment.code`, `segment.rule_id`, `segment.rule_version` phải giống nhau ở
  `/summary`, `/insight` và `evidence` của `/recommendation`.
- `primary_recommendation` của `/summary` phải là **đúng** phần tử `rank = 1` của
  `/recommendation` (`code`, `title`, `rule_id`, `rule_version`, `explanation`
  khớp tuyệt đối, không rút gọn hay viết lại).
- Nếu phát hiện nguồn thuộc khác snapshot, service **không** ghép dữ liệu để trả
  `200`; đây là lỗi nhất quán dữ liệu (`S3-C360-01` §2), trả lỗi theo §7.

### 3.5. Quy tắc PII

- **Không bao giờ** trả `email`, `phone`, `birthday` qua bất kỳ endpoint v1 nào,
  ở bất kỳ vị trí nào (`data`, `evidence`, `message`, `explanation`, example).
- `display_name` là field duy nhất mang tên người, ở trạng thái
  **CONDITIONAL**: chỉ trả giá trị nếu contract cho phép lộ tên ra ngoài phạm vi
  Team B; nếu chưa được duyệt thì trả `null` (schema đã đặt `nullable: true`).
  Sprint 2 dùng tên field `name` cho consumer nội bộ — v1 dùng `display_name`
  theo mock Team C, xem `GAP-07`.
- `error.message` và `explanation` không được chứa PII, không lộ lý do quarantine
  chi tiết, không lộ stack trace/query/path hệ thống.
- Example trong OpenAPI dùng dữ liệu tổng hợp, không dùng dữ liệu thật.
- `request_id` không được nhúng PII.

---

## 4. `GET /v1/customer/{id}/summary`

### 4.1. Mục đích

Một lần gọi trả đủ ngữ cảnh hiển thị cho AI Concierge: profile đã lọc PII, segment
và explanation, tổng `customer_score`, favorite hotel/location, last booking,
recommendation chính và explanation rút gọn.

**Không** trả breakdown RFM chi tiết (`recency_score`, `frequency_score`,
`monetary_score`) — đó là phạm vi `/insight`.

### 4.2. Parameters, status codes

- Path: `id` — §3.1. Query: không có. Request body: không có.
- `200` · `400` · `404` · `409` · `500`.

### 4.3. Schema `data`

| Field | Kiểu | Nullable | Ý nghĩa | Nguồn |
|---|---|---|---|---|
| `customer_id` | integer `>= 1` | Không | Khóa canonical | Customer Profile (`S1-C360-02`) |
| `display_name` | string | **Có** | Tên hiển thị không nhạy cảm; `null` nếu chưa được duyệt lộ tên (§3.5) | Customer Profile |
| `segment` | object | Không | `code`, `label`, `rule_id`, `rule_version`, `explanation` | Customer Score Dataset (`S2-DATA-03`) |
| `score` | object | Không | `customer_score` (`0..100`), `score_scale`, `formula_version` | Customer Score Dataset; công thức `S2-DOC-03` |
| `favorite_hotel` | object | Không | `hotel_id` (nullable), `location` (nullable) | Customer Feature Dataset (`S1-ANL-02`) |
| `last_booking_date` | string `YYYY-MM-DD` | Có | Booking hợp lệ gần nhất; `null` là giá trị nghiệp vụ hợp lệ | Customer Feature Dataset |
| `primary_recommendation` | object | Không | `code`, `title`, `rule_id`, `rule_version`, `explanation` | Recommendation Dataset (`S3-DATA-02`) theo ruleset `S3-C360-02` |
| `explanation` | string không rỗng | Không | Explanation rút gọn = **đúng** `primary_recommendation.explanation` | Rendered explanation |
| `as_of_date` | string `YYYY-MM-DD` | Không | Snapshot | Metadata snapshot |
| `data_version` | string | Không | Phiên bản dữ liệu | Metadata snapshot |
| `rule_version` | string | Không | Ruleset **recommendation** đang active | `S3-C360-02` `version` |

`segment.code` là enum đúng sáu segment chính thức của Sprint 2: `VIP`,
`High Value`, `Potential`, `New Customer`, `Inactive`, `Churn Risk`. v1 **không**
tự tạo hệ mã segment mới; `label` bằng `code` cho tới khi có display catalog được
duyệt (xem `OPEN-05`).

### 4.4. Ví dụ

Xem `components/examples/SummaryRuleMatched` (rule khớp) và
`components/examples/SummaryFallback` (không có rule đủ điều kiện) trong
[customer_intelligence_api_v1_draft.yaml](customer_intelligence_api_v1_draft.yaml).

---

## 5. `GET /v1/customer/{id}/insight`

### 5.1. Mục đích

Trả bức tranh phân tích đầy đủ: profile/context được phép hiển thị, segment và
business explanation, breakdown RFM, `customer_score`, `score_basis`,
`formula_version` và feature evidence cần thiết để diễn giải kết quả.

### 5.2. Parameters, status codes

- Path: `id` — §3.1. Query: không có.
- `200` · `400` · `404` · `409` · `500`.

### 5.3. Schema `data`

| Field | Kiểu | Nullable | Ý nghĩa |
|---|---|---|---|
| `customer_id` | integer `>= 1` | Không | Khóa canonical |
| `profile.display_name` | string | Có | §3.5 |
| `profile.gender` | string | Có | Thuộc tính ít nhạy cảm, phục vụ diễn giải segment |
| `profile.nationality` | string | Có | Như trên |
| `profile.created_at` | string ISO 8601 | Không | Ngữ cảnh tenure; **không** dùng để tự suy diễn New Customer |
| `segment.code` | enum 6 segment | Không | Segment canonical |
| `segment.label` | string | Không | Tên hiển thị |
| `segment.rule_id` | string | Không | Rule segmentation đã quyết định segment |
| `segment.rule_version` | string | Không | Phiên bản rule **segmentation** |
| `segment.explanation` | string | Không | Business explanation của segment |
| `score.recency_score` | integer `1..5` | Không | Breakdown R |
| `score.frequency_score` | integer `1..5` | Không | Breakdown F |
| `score.monetary_score` | integer `1..5` | Không | Breakdown M |
| `score.engagement_score` | integer \| null | **Luôn `null`** | Deferred by scope (`S2-DOC-03` §4) |
| `score.customer_score` | integer `0..100` | Không | Điểm tổng |
| `score.score_scale` | string | Không | **Luôn `"0..100"`** |
| `score.score_basis` | string | Không | **Luôn `"RFM_ONLY"`** |
| `score.active_components` | array | Không | **Luôn `["R","F","M"]`** |
| `score.formula_version` | string | Không | Ví dụ `sprint2-score-rfm-v1` |
| `features.booking_count` | integer `>= 0` | Không | Booking hợp lệ |
| `features.total_revenue` | string(Decimal) | Không | USD, dạng string để tránh sai số float |
| `features.avg_spending` | string(Decimal) | Có | Chi tiêu trung bình/booking hợp lệ |
| `features.last_booking_date` | string `YYYY-MM-DD` | Có | Evidence cho Churn Risk/Inactive |
| `features.days_since_last_booking` | integer | Có | Evidence cho Churn Risk/Inactive |
| `features.favorite_hotel` | object | Không | `hotel_id`/`location`, đều nullable |
| `as_of_date` | string `YYYY-MM-DD` | Không | Snapshot |
| `data_version` | string | Không | Phiên bản dữ liệu |

### 5.4. Ràng buộc bất biến của scope hiện tại

- `engagement_score = null`, `score_basis = "RFM_ONLY"`,
  `active_components = ["R","F","M"]` cho tới khi có formula version mới.
- **Không được tạo Engagement Score proxy** từ RFM, `booking_count`,
  `days_since_last_booking` hay bất kỳ feature nào khác. Trường `engagement_score`
  giữ nguyên trong contract để bật sau này mà không đổi schema.
- Field `features` là **evidence để diễn giải**, không phải nơi tính lại segment
  hay score.

### 5.5. Ví dụ

Xem `components/examples/InsightScored`.

---

## 6. `GET /v1/customer/{id}/recommendation`

### 6.1. Mục đích

Trả danh sách recommendation theo `rank` cùng offer, rule metadata, explanation
đã render và evidence đủ để truy vết ngược về segment/score/rule.

### 6.2. Parameters, status codes

- Path: `id` — §3.1. Query: không có.
- `200` · `400` · `404` · `409` · `500`.

### 6.3. Schema `data`

| Field | Kiểu | Nullable | Ý nghĩa |
|---|---|---|---|
| `customer_id` | integer `>= 1` | Không | Khóa canonical |
| `recommendations` | array (`minItems: 1`) | Không | Sắp xếp tăng dần theo `rank`. v1 chỉ có một recommendation chính (`rank = 1`) theo `S3-C360-01` §1.1; giữ dạng list để version sau mở rộng mà không đổi shape |
| `as_of_date` | string `YYYY-MM-DD` | Không | Snapshot |
| `data_version` | string | Không | Phiên bản dữ liệu |
| `rule_version` | string | Không | Ruleset recommendation active; bằng `recommendations[].rule_version` |

**`recommendations[]`:**

| Field | Kiểu | Nullable | Ý nghĩa |
|---|---|---|---|
| `rank` | integer `>= 1` | Không | `1` cho recommendation chính và cho fallback |
| `code` | string không rỗng | Không | Offer code theo production matrix `S3-C360-02` §7, hoặc `GENERAL_OFFER` khi fallback |
| `title` | string không rỗng | Không | Offer title tương ứng |
| `rule_id` | string không rỗng | Không | Rule đã match, hoặc `SYSTEM_FALLBACK` |
| `rule_version` | string không rỗng | Không | **Luôn** là `version` của ruleset đang active, kể cả fallback |
| `evidence` | object | Không | §6.4 |
| `explanation` | string không rỗng | Không | Đã render từ `explanation_template`; không còn placeholder, không rỗng, không bịa evidence |

### 6.4. `evidence` — field bắt buộc và field đề xuất

**Bắt buộc trong draft này:**

| Field | Kiểu | Ý nghĩa |
|---|---|---|
| `outcome` | enum `MATCHED` \| `NO_ELIGIBLE_RULE_MATCHED` | Kết quả đánh giá ruleset |
| `detail` | string \| null | Với fallback bằng đúng `Không có rule đủ điều kiện nào khớp customer.`; có thể `null` khi `MATCHED` |
| `segment` | enum 6 segment | Persona/segment nguồn |
| `segmentation_rule_id` | string | Rule segmentation Sprint 2 |
| `segmentation_rule_version` | string | Phiên bản rule segmentation |
| `customer_score` | integer `0..100` | Điểm tổng |
| `recency_score` / `frequency_score` / `monetary_score` | integer `1..5` | Evidence RFM |
| `secondary_flags` | array (`[]` hoặc `["VIP"]`) | Cờ phụ, giữ trong evidence, **không** tạo persona thứ hai và không ghi đè primary segment |
| `formula_version` | string | Truy vết về công thức score |
| `as_of_date`, `data_version` | string | Metadata snapshot |

**Field ĐỀ XUẤT — chưa chốt (`x-status: PROPOSED`):**

| Field | Kiểu | Trạng thái |
|---|---|---|
| `matched_conditions` | array\<{`field`, `operator`, `expected`, `actual`}\> | **ĐỀ XUẤT.** Chỉ trở thành contract sau khi Rule Processor (`S3-DATA-01`) xác nhận output evidence |
| `missing_features` | array\<string\> | **ĐỀ XUẤT.** Tên field bị thiếu khi rule bị đánh dấu `NOT_EVALUATED_MISSING_FEATURE` (`S3-C360-02` §9) |

Hai field này **không** nằm trong danh sách `required` của schema và consumer
**không** được coi là đã chốt trong v1 draft. Mock Team C hiện đặt chúng là
bắt buộc — đó là mock preview, không phải contract production (xem `GAP-11`).

### 6.5. Fallback — bám đúng `S3-C360-02`

Khi không có rule `enabled` nào đủ điều kiện khớp customer, API trả `200` với
đúng một phần tử:

| Field | Giá trị bắt buộc |
|---|---|
| `rule_id` | `SYSTEM_FALLBACK` |
| `rank` | `1` |
| `rule_version` | `version` của ruleset đang active (artifact hiện tại: `"1.0"`) |
| `code` | `GENERAL_OFFER` |
| `title` | `Ưu đãi phổ thông` |
| `evidence.outcome` | `NO_ELIGIBLE_RULE_MATCHED` |
| `evidence.detail` | `Không có rule đủ điều kiện nào khớp customer.` |
| `explanation` | `Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer.` |

Quy tắc:

- `rule_version` của fallback **luôn phản ánh active version**, không giữ version
  cũ (`S3-C360-02` §10).
- `explanation` đã render, **không** còn placeholder `{...}` chưa thay thế.
- Fallback là kết quả nghiệp vụ hợp lệ ⇒ HTTP `200`, **không** phải error.
- Fallback **không** dùng để che giấu lỗi cấu hình, lỗi snapshot hay lỗi vận
  hành; các trường hợp đó trả error theo §7 (`S3-C360-01` §8).
- Ví dụ điển hình của fallback trong v1: customer có segment `New Customer` —
  persona này nằm trong `excluded_personas` nên không có production rule nào
  tham chiếu, do đó không rule nào khớp và kết quả là `SYSTEM_FALLBACK`.

### 6.6. Ví dụ

`components/examples/RecommendationRuleMatched` (khớp `REC-VIP-001`) và
`components/examples/RecommendationFallback` (`SYSTEM_FALLBACK`).

---

## 7. Error contract tối thiểu

### 7.1. Envelope lỗi

```json
{
  "success": false,
  "code": "CUSTOMER_NOT_FOUND",
  "message": "No customer found for the requested id.",
  "request_id": "req-2026-07-23-0000000000000005",
  "data": null
}
```

`data` **luôn `null`** khi lỗi; `request_id` **luôn có mặt**.

### 7.2. Catalog

| HTTP | `code` | Khi nào | Áp dụng |
|---|---|---|---|
| `400` | `INVALID_CUSTOMER_ID` | `id` không phải canonical positive integer | Cả 3 endpoint |
| `404` | `CUSTOMER_NOT_FOUND` | `id` hợp lệ nhưng customer không tồn tại trong snapshot (gồm cả customer bị quarantine) | Cả 3 endpoint |
| `409` | `SCORE_NOT_READY` | Customer tồn tại, hợp lệ, nhưng Customer Score Dataset của snapshot hiện hành chưa sẵn sàng / chưa có row tương ứng | Cả 3 endpoint |
| `500` | `INTERNAL_ERROR` | Lỗi máy chủ không lường trước, gồm cả lỗi nhất quán snapshot và ruleset không hợp lệ | Cả 3 endpoint |

Quy tắc:

- **Không** trả dữ liệu stale dưới dạng `200` khi nguồn chưa sẵn sàng.
- **Không** dùng `404` cho tình huống dataset chưa sẵn sàng, và ngược lại.
- `message` là thông điệp trung tính, không phân biệt chi tiết lý do quarantine.
- Cấu hình ruleset không hợp lệ ⇒ hệ thống giữ last valid version
  (`S3-C360-02` §11); nếu không có version hợp lệ nào để phục vụ thì trả `500`,
  **không** trả fallback để che lỗi cấu hình.

### 7.3. Vì sao v1 draft không định nghĩa `422`

`422` chỉ được thêm khi có tình huống nghiệp vụ rõ ràng **không trùng** với `404`
hay `409`. Ba tình huống đã rà soát đều đã có mã riêng:

| Tình huống | Đã có mã |
|---|---|
| `id` sai định dạng | `400` |
| Customer không tồn tại / bị quarantine | `404` |
| Score Dataset chưa phát hành hoặc thiếu row | `409` |

Vì cả ba endpoint đều **không** có request body và **không** có query parameter,
v1 draft không có payload nghiệp vụ nào để "hợp lệ về cú pháp nhưng sai nghiệp
vụ". Do đó `422` **không** được định nghĩa. Nếu sau này phát sinh tình huống rõ
ràng (ví dụ query parameter lọc rule), việc thêm `422` sẽ theo vùng xám §2.3.

---

## 8. Mapping endpoint → nguồn dữ liệu → task cung cấp

| Endpoint | Nguồn dữ liệu | Task cung cấp |
|---|---|---|
| `/v1/customer/{id}/summary` | Customer Profile + Customer Feature Dataset + Customer Score Dataset + Recommendation Dataset | `S1-C360-02`, `S1-ANL-02`, `S2-DATA-03`, `S3-DATA-02` |
| `/v1/customer/{id}/insight` | Customer Profile + Customer Feature Dataset + Customer Score Dataset | `S1-C360-02`, `S1-ANL-02`, `S2-DATA-03` |
| `/v1/customer/{id}/recommendation` | Recommendation Dataset (rule/fallback theo ruleset active) + evidence từ Score/Feature Dataset | `S3-DATA-01` (Rule Processor), `S3-DATA-02` (Pipeline/Dataset), ruleset `S3-C360-02` |

API v1 **không** đọc trực tiếp database Team A và **không** tính lại metric gốc.

---

## 9. Contract gaps

Bảng đối chiếu đầy đủ giữa API Sprint 2 đang chạy, mock Team C và API v1 draft
nằm ở [customer_intelligence_api_contract_gaps_draft.md](customer_intelligence_api_contract_gaps_draft.md).
Mọi gap đều có owner và trạng thái; không gap nào được coi là đã chốt trong tài
liệu này.

---

## 10. Known limitations

- **Mock Team C chỉ là preview.** `team-c-api-contract/openapi.yaml` chỉ có
  `summary` và `recommendation`, dùng score/segment/offer preview
  (`GOLD`/`SILVER`/`BRONZE`, thang `3..15`, `team-b-mock-v1`). Đây **không** phải
  business rule production và không được dùng làm nguồn chuẩn.
- **Rule/fallback lấy `S3-C360-02` làm nguồn chuẩn**, hiện ở trạng thái `REVIEW`
  (chưa merge vào `develop`), nên `rule_version = "1.0"` trong example là giá trị
  của artifact hiện tại, không phải bằng chứng production.
- **Segmentation rule** vẫn ở approved draft `s2-segmentation-draft-v1`.
- **Recommendation Dataset chưa tồn tại** (`S3-DATA-01`/`S3-DATA-02` đang
  `BACKLOG`); mọi ví dụ recommendation trong tài liệu là minh họa cấu trúc.
- **Authentication, timeout, retry, rate limit, pagination** chưa được chốt.
  Theo backlog, thiếu xác nhận authentication của Team A **không** chặn việc hoàn
  thiện route/response/Swagger/Error Handling.
- **Engagement** vẫn deferred; không có proxy nào được phép tạo.

---

## 11. Điểm cần Vương và Team C chốt

| ID | Điểm mở | Cần ai chốt | Nếu không chốt thì sao |
|---|---|---|---|
| `OPEN-01` | **Envelope v1**: giữ `success/message/data` (tương thích mock Team C) hay hợp nhất về `data/meta/error` của API Sprint 2 | Vương + Team C | `S3-ANL-02` không thể implement response; Team C phải sửa client nếu đổi sau |
| `OPEN-02` | **Team C có dùng `/insight` không** (mock hiện chỉ có summary + recommendation) | Team C | Không biết mức độ ưu tiên/độ phủ test của `/insight` |
| `OPEN-03` | **`evidence.matched_conditions` và `evidence.missing_features`**: giữ optional, chuyển thành required, hay bỏ | Vương + `S3-DATA-01` | Không chốt được `required` của evidence; Team C không biết có được hiển thị hay không |
| `OPEN-04` | **Timeout, retry an toàn, authentication** (retry chỉ áp cho `GET` idempotent; auth chờ Team A) | Team C + Team A + Vương | `S3-DOC-01` Integration Guide thiếu thông tin bắt buộc |
| `OPEN-05` | **`segment.code`**: dùng chuỗi segment canonical của Sprint 2 (`High Value`) hay bổ sung mã uppercase (`HIGH_VALUE`) | Vương | Client phải parse chuỗi có khoảng trắng; đổi sau là breaking |
| `OPEN-06` | **`rule_version` cấp `data`**: giữ nghĩa "ruleset recommendation" và bỏ khỏi `/insight`, hay đổi tên thành `recommendation_rule_version` cho rõ | Vương + Team C | Rủi ro client đọc nhầm version segmentation/recommendation |
| `OPEN-07` | **Thang điểm và tên field score**: production `customer_score` `0..100` vs mock `total` `3..15` | Team C | Client Team C hiển thị sai thang điểm |
| `OPEN-08` | **Mã lỗi riêng cho Recommendation Dataset chưa sẵn sàng** (`RECOMMENDATION_NOT_READY`) hay dùng chung `409 SCORE_NOT_READY` | Vương | Không phân biệt được nguyên nhân khi vận hành |
| `OPEN-09` | **`display_name` có được lộ ra ngoài Team B không** | Vương | Field phải trả `null`, ảnh hưởng hiển thị của AI Concierge |
| `OPEN-10` | **Ngôn ngữ**: `message` tiếng Anh, `explanation` tiếng Việt (do template ruleset) | Team C | AI Concierge hiển thị lẫn hai ngôn ngữ |
| `OPEN-11` | **Coexistence/deprecation** giữa 4 endpoint Sprint 2 không version và `/v1` | Vương | Không rõ consumer nội bộ phải chuyển sang `/v1` khi nào |

---

## 12. Đối chiếu acceptance criteria `S3-ANL-01`

Acceptance criteria (`BACKLOG/SPRINT_3_RECOMMENDATION_API.md`, `S3-ANL-01`):

- [x] Đặc tả đủ `GET /v1/customer/{id}/summary`, `/insight`, `/recommendation` (§4–§6).
- [x] Ánh xạ tới route logic chính thức không version (§1).
- [x] Mỗi endpoint có request, response field/type, example, status code, error envelope, data/rule version và as-of date (§3–§7 + OpenAPI draft).
- [x] Mọi recommendation trả `rule_id`, `rule_version`, evidence và explanation (§6.3–§6.4).
- [x] Fallback dùng `SYSTEM_FALLBACK`, active ruleset version, evidence `NO_ELIGIBLE_RULE_MATCHED`, explanation và recommendation code/title (§6.5).
- [x] Quy tắc tương thích trong `/v1` và điều kiện tạo version mới được ghi rõ (§2.3–§2.4).
- [x] Path validation `id` canonical positive integer; `400 INVALID_CUSTOMER_ID`; `404 CUSTOMER_NOT_FOUND` (§3.1).
- [x] Error tối thiểu `400`/`404`/`409 SCORE_NOT_READY`/`500`; lý do không thêm `422` (§7).
- [x] PII policy: không email/phone/birthday; `display_name` conditional; error/example không lộ dữ liệu nhạy cảm (§3.5).
- [x] Bảng contract gaps đối chiếu API Sprint 2, mock Team C và API v1 (§9 + tài liệu gaps).
- [ ] **Chưa** đạt: Team C và Vương review/chốt các điểm `OPEN-*` (§11). Task **không** được đánh dấu DONE trước khi có xác nhận này.

---

## Tài liệu tham chiếu

- [Customer Insight API Spec Sprint 2](../../sprint2/minh/customer_insight_api_spec.md)
- [Recommendation Rule Schema `S3-C360-02`](../vuong020304/recommendation_rule_schema.md)
- [Recommendation Strategy v1.0 `S3-C360-01`](../vuong020304/recommendation_strategy_v1.md)
- [Recommendation rules YAML](../vuong020304/recommendation_rules_v1.yaml)
- [Team C mock contract](../../../team-c-api-contract/openapi.yaml) và [CONTEXT](../../../team-c-api-contract/CONTEXT.md)
- [Backlog Sprint 3](../../../BACKLOG/SPRINT_3_RECOMMENDATION_API.md)
