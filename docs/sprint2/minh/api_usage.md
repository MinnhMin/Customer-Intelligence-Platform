# Hướng dẫn sử dụng Customer Insight API (Sprint 2)

Tài liệu hướng dẫn thực hành dành cho **Team C / consumer API**. Mục tiêu là giúp
bạn gọi đúng bốn endpoint Insight của Sprint 2, hiểu response envelope, các mã lỗi
và ý nghĩa nghiệp vụ của segment/score — mà không phải đọc lại toàn bộ đặc tả.

Đây **không** phải là đặc tả contract đầy đủ. Khi cần chi tiết field-by-field, ràng
buộc và quyết định thiết kế, tra cứu:

- [API Specification](customer_insight_api_spec.md) — contract đầy đủ (`S2-ANL-01`).
- [Segmentation Rule Definition](../vuong020304/segmentation_rule_definition.md) — rule và ý nghĩa segment (`S2-DOC-02`).
- [Score Formula](score_formula.md) — công thức RFM và scope RFM-only (`S2-DOC-03`).

> **Trạng thái:** Sprint 2, RFM-only, rule ở mức approved draft. Các giá trị ví dụ
> trong tài liệu này là minh họa approved-draft, **không** phải dữ liệu production.
> Số liệu thực do dữ liệu của từng run cung cấp.

---

## 1. Mục đích, phạm vi và đối tượng sử dụng

**Mục đích.** Cung cấp một API read-only để consumer tra cứu **profile**, **segment**
và **score** của từng customer, cùng **danh mục segment** chính thức. Bốn quyết định
kinh doanh được phục vụ: voucher targeting, upsell, churn risk, VIP identification.

**Phạm vi Sprint 2.** Bốn endpoint dưới đây, đường dẫn **không gắn phiên bản
(unversioned)**:

| Endpoint | Trả về |
|---|---|
| `GET /customer/{id}/profile` | Profile nhận dạng + khối feature/metric |
| `GET /customer/{id}/segment` | Segment duy nhất + điểm tổng `customer_score` |
| `GET /customer/{id}/score` | Breakdown R/F/M + `customer_score` |
| `GET /segments` | Danh mục sáu segment chính thức |

**Đối tượng sử dụng.** Team C và các downstream consumer nội bộ (Marketing, CRM,
Dashboard) được chỉ định trong `S2-INT-01`.

**Ngoài phạm vi Sprint 2:** recommendation, contract `/v1/...` (Sprint 3),
authentication/authorization, rate limit, pagination ở phía API.

---

## 2. Base URL

| Môi trường | Base URL |
|---|---|
| **Hosted demo (synthetic)** | `https://customer-intelligence-api-demo.onrender.com` |
| Swagger UI demo | `https://customer-intelligence-api-demo.onrender.com/docs` |
| Local demo (Team B) | `http://127.0.0.1:8000` — xem [Phụ lục A](#phụ-lục-a-team-b--demo-local). |

- Hosted demo đã sẵn sàng để Team C gọi thử end-to-end mà không cần chạy API cục bộ.
- Đường dẫn Sprint 2 là **unversioned**: dùng `/customer/{id}/segment`, **không** dùng
  `/v1/customer/{id}/segment`. Việc hợp nhất vào `/v1` là phạm vi Sprint 3.

### 2.1. Giới hạn của hosted demo

Hosted demo là môi trường thử nghiệm, **không phải production deployment**:

- Đây là **public demo chạy trên synthetic fixture**; dữ liệu trả về là dữ liệu sinh
  tổng hợp, không phải dữ liệu khách hàng thật.
- **Không** gửi dữ liệu khách hàng thật, token, cookie hay bất kỳ credential nào tới
  endpoint này.
- API **chưa** có authentication/authorization và **chưa** cấu hình CORS (xem
  [§9](#9-giới-hạn-pii-authcors)).
- Hạ tầng Render Free có thể **cold start / sleep**: request đầu tiên có thể chậm vài
  chục giây. **Không có SLA**, không cam kết uptime hay thời gian phản hồi.
- **Không** dùng số liệu từ demo làm kết quả business/production; đó là output minh họa
  của fixture synthetic.

### 2.2. Quickstart cho Team C trên hosted demo

Copy-paste trong PowerShell (dùng `curl.exe` để tránh alias `Invoke-WebRequest`):

```powershell
$baseUrl = "https://customer-intelligence-api-demo.onrender.com"

curl.exe -i "$baseUrl/health"
curl.exe -i "$baseUrl/customer/1/profile"
curl.exe -i "$baseUrl/customer/1/segment"
curl.exe -i "$baseUrl/customer/1/score"
curl.exe -i "$baseUrl/segments"
```

- `customer 1` là **synthetic demo customer** của fixture, không phải customer thật;
  các id khác có thể trả `404` tùy fixture.
- Request đầu tiên có thể chậm do cold start — hãy chờ và thử lại trước khi kết luận
  API lỗi.
- Có thể thử tương tác trực tiếp trên [Swagger UI demo](https://customer-intelligence-api-demo.onrender.com/docs).

---

## 3. Response envelope

Mọi response (thành công và lỗi) dùng chung một envelope:

```json
{
  "data":  { },
  "meta":  { },
  "error": null
}
```

- `data`: payload nghiệp vụ khi thành công; `null` khi lỗi.
- `meta`: metadata snapshot; **luôn là object** và luôn có `generated_at`.
- `error`: `null` khi thành công; object mã lỗi khi lỗi.

**Metadata (`meta`) mà consumer nên quan tâm:**

| Field | Ý nghĩa | Áp dụng |
|---|---|---|
| `as_of_date` | Ngày chốt snapshot (`YYYY-MM-DD`) của dữ liệu trả về | Mọi endpoint |
| `data_version` | Phiên bản định nghĩa/contract sinh dữ liệu (vd `"sprint1"`) | Mọi endpoint |
| `run_id` | Định danh snapshot: `/profile` dùng `SOURCE_RUN_ID`; `/segment` và `/score` dùng `SCORE_DATASET_RUN_ID` | Mọi endpoint customer (`/customer/{id}/...`) |
| `generated_at` | Thời điểm server tạo response (ISO 8601) — không thay `as_of_date` | Mọi endpoint |
| `segment_catalog_version` | Phiên bản danh mục segment | Chỉ `/segments` |

Nguyên tắc: cùng một customer, `as_of_date` / `data_version` / `run_id` giữa `/segment`
và `/score` phải trùng nhau (cùng snapshot). Ở response `500`, các metadata phụ thuộc
nguồn có thể là `null` nhưng key vẫn có mặt; `generated_at` không bao giờ `null`.

**Khuyến nghị cho consumer dùng schema đóng:** envelope có thể **bổ sung** field mới
mà không đổi route/mã lỗi. Nếu bạn dùng schema strict (`additionalProperties: false`),
hãy cập nhật schema để chấp nhận field mới (ví dụ `customer_score` trong `/segment`)
thay vì fail. Field chưa biết nên được bỏ qua an toàn.

---

## 4. Bảng status / error và cách xử lý

Khi lỗi, `data = null` và `error` có cấu trúc:

```json
{ "code": "<ENUM>", "message": "<mô tả người-đọc-được>", "customer_id": 123 }
```

`error.customer_id` thường echo lại id yêu cầu nếu parse được. Tuy nhiên lỗi cấp
snapshot (ví dụ Score Dataset chưa sẵn sàng hoặc corrupt) có thể trả `null` dù id hợp
lệ; dùng URL/request log của chính consumer để đối chiếu request, không dùng field này
làm correlation id.

| HTTP | `error.code` | Nguyên nhân | Consumer nên làm gì |
|---|---|---|---|
| `400` | `INVALID_CUSTOMER_ID` | `{id}` có mặt nhưng không phải số nguyên dương (vd `abc`, `-3`, `1.5`) | Sửa tham số đầu vào; không retry với cùng id sai |
| `404` | `CUSTOMER_NOT_FOUND` | Customer không tồn tại; với `/segment` và `/score`, cũng áp dụng cho customer bị quarantine | Coi như không có dữ liệu cho endpoint đã gọi; không retry; không suy đoán tồn tại từ thông điệp |
| `409` | `SCORE_NOT_READY` | Customer hợp lệ nhưng Score Dataset chưa có dòng/chưa cấu hình | Chờ Team B phát hành score; retry sau; **không** coi là `404` |
| `500` | `INTERNAL_ERROR` | Snapshot nguồn không đọc được, hoặc Score Dataset tồn tại nhưng corrupt | Retry với backoff; báo Team B nếu kéo dài; đọc `meta.generated_at` để log |

Lưu ý phân biệt:

- `400` (id sai định dạng) khác `404` (id đúng định dạng nhưng không tồn tại).
- `/profile` của customer bị quarantine vẫn trả `200`, với
  `feature_availability = "UNAVAILABLE_PREVALIDATION"` và `features = null`; chỉ
  `/segment` và `/score` trả `404` cho customer này.
- `404` khác `409`: `404` là customer không có dữ liệu cho endpoint đã gọi (hoặc bị
  quarantine ở `/segment`/`/score`), `409` là customer hợp lệ nhưng score chưa sẵn sàng.
- `GET /segments` **không** có `{id}` nên chỉ trả `200` hoặc `500`.
- Thông điệp lỗi không chứa PII, stack trace hay chi tiết nội bộ; đừng parse
  `message` để lấy logic — hãy dựa vào `error.code`.

---

## 5. Ví dụ theo từng endpoint

> **Đây là ví dụ minh họa theo schema/contract approved-draft**, **không** phải output
> runtime hay dữ liệu production. `{id}` dùng `1001` và các giá trị điểm/segment/run_id
> chỉ để minh họa cấu trúc envelope; `customer_id` và giá trị thực **phụ thuộc
> snapshot/run**. Xem [§6](#6-kịch-bản-local-demo-đã-kiểm-thử) cho kịch bản request
> runtime thật đã dùng để kiểm thử.

### 5.1. `GET /customer/{id}/profile`

Trả identity (`profile`) và metric (`features`). Khi feature row bị pre-validation
quarantine, `feature_availability = "UNAVAILABLE_PREVALIDATION"` và `features = null` —
**phải kiểm `feature_availability` trước khi đọc `features`**. Không coi `null`/`0`
bên trong `features` là tín hiệu "không có dữ liệu".

Request:

```http
GET /customer/1001/profile
```

Response `200`:

```json
{
  "data": {
    "feature_availability": "AVAILABLE",
    "profile": {
      "customer_id": 1001,
      "name": "Yuki Tanaka",
      "gender": null,
      "nationality": "Japanese",
      "created_at": "2026-01-05T00:00:00+00:00",
      "updated_at": "2026-07-20T00:00:00+00:00"
    },
    "features": {
      "booking_count": 5,
      "total_revenue": "350.00",
      "avg_spending": "70.00",
      "last_booking_date": "2026-07-20",
      "days_since_last_booking": 3,
      "favorite_hotel_id": 10,
      "favorite_location": "Da Nang"
    }
  },
  "meta": {
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "run_id": "run-2026-07-23-001",
    "generated_at": "2026-07-23T09:00:00+00:00"
  },
  "error": null
}
```

`email`, `phone`, `birthday` **không** xuất hiện (xem [§9 PII](#9-giới-hạn-pii-authcors)).

### 5.2. `GET /customer/{id}/segment`

Tra cứu nhanh "segment + điểm tổng" trong một lần gọi. Muốn breakdown R/F/M thì gọi
`/score`.

Request:

```http
GET /customer/1001/segment
```

Response `200`:

```json
{
  "data": {
    "customer_id": 1001,
    "segment": "VIP",
    "customer_score": 83,
    "secondary_flags": [],
    "rule_id": "SEG_VIP",
    "rule_version": "s2-segmentation-draft-v1",
    "explanation": "Đạt rule VIP theo S2-DOC-02; không có rule precedence cao hơn khớp.",
    "as_of_date": "2026-07-23",
    "data_version": "sprint1"
  },
  "meta": {
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "run_id": "run-2026-07-23-001",
    "generated_at": "2026-07-23T09:00:00+00:00"
  },
  "error": null
}
```

Ý nghĩa các field (chi tiết ở [Rule Definition](../vuong020304/segmentation_rule_definition.md)):

- `segment`: **một** trong sáu giá trị chính thức — `VIP`, `High Value`, `Potential`,
  `New Customer`, `Inactive`, `Churn Risk`. Không bao giờ `null` hay ngoài enum.
  `Potential` là **fallback** cho customer hợp lệ chưa khớp rule chuyên biệt (không
  phải nơi chứa dữ liệu lỗi).
- `secondary_flags`: cờ phụ **không quyết định** segment chính; chỉ nhận `[]` hoặc
  `["VIP"]`. Dùng để giữ tín hiệu VIP khi primary bị precedence cao hơn chiếm (vd
  Churn Risk + VIP).
- `rule_id`: định danh rule quyết định segment (vd `SEG_VIP`, `SEG_POTENTIAL_FALLBACK`).
- `rule_version`: phiên bản rule, hiện `s2-segmentation-draft-v1`.
- `explanation`: câu giải thích người-đọc-được vì sao ra segment.
- `customer_score`: **điểm tổng RFM-only** (integer `0..100`), bằng đúng giá trị
  `/score` trả cho cùng customer/snapshot.

### 5.3. `GET /customer/{id}/score`

Trả bộ điểm R/F/M và điểm tổng theo `sprint2-score-rfm-v1`. Scope hiện tại là
**RFM-only**: Engagement bị hoãn.

Request:

```http
GET /customer/1001/score
```

Response `200`:

```json
{
  "data": {
    "customer_id": 1001,
    "recency_score": 5,
    "frequency_score": 4,
    "monetary_score": 4,
    "engagement_score": null,
    "customer_score": 83,
    "score_basis": "RFM_ONLY",
    "active_components": ["R", "F", "M"],
    "formula_version": "sprint2-score-rfm-v1",
    "as_of_date": "2026-07-23",
    "data_version": "sprint1"
  },
  "meta": {
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "run_id": "run-2026-07-23-001",
    "generated_at": "2026-07-23T09:00:00+00:00"
  },
  "error": null
}
```

Ý nghĩa score RFM-only (chi tiết ở [Score Formula](score_formula.md)):

- `recency_score` / `frequency_score` / `monetary_score`: điểm thành phần integer
  `1..5`. Recency: càng gần đây điểm càng cao; Frequency: càng nhiều booking điểm càng
  cao; Monetary: chi càng nhiều điểm càng cao (USD-only).
- `customer_score`: điểm tổng chuẩn hóa `0..100`, `ROUND_HALF_UP` từ tổng R+F+M.
- `engagement_score`: **luôn `null`** trong scope hiện tại (deferred by scope-change).
- `score_basis`: **luôn `"RFM_ONLY"`**.
- `active_components`: **luôn `["R", "F", "M"]`**.
- `formula_version`: **luôn `"sprint2-score-rfm-v1"`**.

Bốn giá trị bất biến trên chỉ đổi khi có formula version mới; hãy đọc chúng thay vì
giả định, để tương thích khi Engagement được bật sau này.

### 5.4. `GET /segments`

Danh mục sáu segment chính thức + metadata diễn giải. Đây là **danh mục tra cứu**,
**không** phải Segment Distribution (số lượng/tỷ lệ customer) của Dashboard.

Request:

```http
GET /segments
```

Response `200`:

```json
{
  "data": {
    "segments": [
      { "segment": "Churn Risk",   "precedence_rank": 1, "is_fallback": false, "business_role": "Khách có dấu hiệu rời bỏ, ưu tiên giữ chân." },
      { "segment": "VIP",          "precedence_rank": 2, "is_fallback": false, "business_role": "Khách giá trị/gắn bó cao, ưu tiên chăm sóc." },
      { "segment": "High Value",   "precedence_rank": 3, "is_fallback": false, "business_role": "Giá trị cao nhưng chưa đạt VIP." },
      { "segment": "New Customer", "precedence_rank": 4, "is_fallback": false, "business_role": "Khách mới theo tín hiệu lifecycle được xác nhận." },
      { "segment": "Inactive",     "precedence_rank": 5, "is_fallback": false, "business_role": "Từng hoạt động nhưng đã ngừng theo rule chính thức." },
      { "segment": "Potential",    "precedence_rank": 6, "is_fallback": true,  "business_role": "Fallback cho customer hợp lệ chưa khớp rule chuyên biệt." }
    ]
  },
  "meta": {
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "segment_catalog_version": "s2-segmentation-draft-v1",
    "generated_at": "2026-07-23T09:00:00+00:00"
  },
  "error": null
}
```

Danh mục **chỉ** gồm sáu segment; không có `Unknown`/`Unclassified`, không kèm
threshold/rule condition (threshold nằm ở Rule Definition).

---

## 6. Kịch bản local demo đã kiểm thử

Các request dưới đây là **kịch bản runtime thật** chạy trên **reconciliation fixture
local** đã dùng để kiểm thử đối soát `S2-ANL-04` (dataset ↔ API ↔ Dashboard). Đây là
**dữ liệu demo, không phải production** và **không** phải bằng chứng Team C / downstream
đã tích hợp thật (việc đó thuộc `S2-INT-01`). Trong fixture này, snapshot có
`as_of_date = 2026-07-23`, `data_version = sprint1`, và `customer_id = 1` là một
**customer đại diện segment VIP**.

Cách sinh và chạy fixture (mock, không commit) được mô tả trong
[Reconciliation Implementation Evidence](reconciliation_implementation.md).

| Request | Status kỳ vọng | Kiểm tra chính |
|---|---|---|
| `GET /customer/1/profile` | `200` | Trả `data.profile` của customer 1 (không chứa các PII bị loại trừ: email/phone/birthday); `feature_availability` phản ánh trạng thái pre-validation |
| `GET /customer/1/segment` | `200` | `data.segment == "VIP"`; có `customer_score`, `rule_id`, `rule_version` |
| `GET /customer/1/score` | `200` | Score RFM-only: `score_basis == "RFM_ONLY"`, `engagement_score == null`, `active_components == ["R","F","M"]` |
| `GET /segments` | `200` | Danh mục **đúng sáu segment** chính thức, không thiếu/dư/trùng |
| `GET /customer/999999/segment` | `404` | `error.code == "CUSTOMER_NOT_FOUND"` |

Ràng buộc nhất quán cần kiểm giữa hai endpoint của cùng customer 1: `customer_score`,
`as_of_date`, `data_version` và `run_id` trong `meta` của `/segment` và `/score` phải
**trùng khớp** (cùng một snapshot).

> Không chép toàn bộ JSON response runtime vào tài liệu này; `run_id`, giá trị score
> và các giá trị cụ thể lấy trực tiếp từ response của run bạn đang chạy.

---

## 7. Nguyên tắc release / đối chiếu metadata

**Snapshot của hosted demo hiện tại** (synthetic, không phải production):

| Cấu hình | Giá trị |
|---|---|
| `SOURCE_RUN_ID` | `render-demo-source-v1` |
| `SCORE_DATASET_RUN_ID` | `render-demo-score-v1` |
| `as_of_date` | `2026-07-23` |
| `data_version` | `sprint1` |

Team C **phải kiểm** `as_of_date`, `data_version` và `run_id` trong `meta` của mọi
Insight response (`/customer/...` và `/segments`) trước khi dùng dữ liệu, để chắc
chắn đang đọc đúng snapshot. Endpoint `/health` chỉ là liveness probe nên không có
`meta` snapshot.

Cách đọc `meta.run_id` cho đúng:

- `/customer/{id}/profile` → `meta.run_id` là **source run ID** (`SOURCE_RUN_ID`).
- `/customer/{id}/segment` và `/customer/{id}/score` → `meta.run_id` là **score dataset
  run ID** (`SCORE_DATASET_RUN_ID`).
- Vì vậy `run_id` của `/profile` **khác** `run_id` của `/segment` / `/score` là **đúng
  thiết kế**, không phải lỗi dữ liệu.
- Ngược lại, `/segment` và `/score` của cùng một customer **phải khớp nhau** về
  `as_of_date`, `data_version`, `run_id` và `customer_score`.

Nguyên tắc chung khi đối chiếu release:

- Team C **đối chiếu metadata response** (`as_of_date`, `data_version`, `run_id`,
  `segment_catalog_version`) với **release note do Team B cung cấp** để chắc chắn đang
  đọc đúng snapshot.
- Team C **không** cần tự tạo output file, tính checksum, hay tự đặt run ID — đó là
  việc của pipeline/Team B. Consumer chỉ đọc và đối chiếu metadata có sẵn trong
  response.
- Nếu metadata trong response không khớp release note mong đợi, coi như snapshot chưa
  đúng và liên hệ Team B, thay vì tự suy diễn.

---

## 8. Ghi chú scope quan trọng

- **RFM-only:** `engagement_score = null`, `score_basis = "RFM_ONLY"`,
  `active_components = ["R","F","M"]` cho tới khi có behavioral input + formula version
  mới.
- **Rule ở approved draft:** `rule_version = s2-segmentation-draft-v1` là bản đã khớp
  implementation Sprint 2, **chưa** phải production rule.
- **Unversioned path:** không dùng `/v1` trong Sprint 2.
- **Không sinh dữ liệu giả:** `/profile` của customer bị quarantine chỉ báo feature
  không sẵn sàng; `/segment` và `/score` trả `404`. Customer hợp lệ nhưng chưa có score
  trả `409` — API không trả score/segment bịa hay stale.

---

## 9. Giới hạn PII, auth/CORS

- API **không** trả `email`, `phone`, `birthday` qua bất kỳ endpoint nào. Chỉ có
  `customer_id`, `name` và thuộc tính ít nhạy cảm (`gender`, `nationality`).
- API Sprint 2 **chưa** có authentication/authorization và **chưa** cấu hình CORS.
  Vì vậy **không** dùng để public dữ liệu thật ra ngoài; chỉ phục vụ consumer nội bộ
  trong môi trường được kiểm soát. Cũng vì lý do này, hosted demo ở [§2](#2-base-url)
  chỉ chạy **synthetic fixture** (xem [§2.1](#21-giới-hạn-của-hosted-demo)). Access
  control và public exposure là phạm vi Sprint 3.
- Không log/echo PII trong error hay response.

---

## Phụ lục A: Team B / demo local

Phần này dành cho **Team B phát triển và debug** — người chạy API cục bộ. Consumer chỉ
cần Base URL ở [§2](#2-base-url) (hosted demo hoặc Base URL do Team B cung cấp).

**Base URL local:** `http://127.0.0.1:8000`
**Swagger UI local:** `http://127.0.0.1:8000/docs`

**Lệnh chạy API cục bộ:**

```powershell
uvicorn customer_intelligence.api.app:app --host 127.0.0.1 --port 8000
```

**Smoke test nhanh (customer id phụ thuộc dữ liệu run):**

```powershell
curl http://127.0.0.1:8000/segments
curl http://127.0.0.1:8000/customer/1/profile
curl http://127.0.0.1:8000/customer/1/segment
curl http://127.0.0.1:8000/customer/1/score
curl http://127.0.0.1:8000/customer/999999/segment   # kỳ vọng 404
```

API là service artifact-backed: nó đọc Customer Profile / Feature Dataset (`SOURCE_RUN_ID`)
và Customer Score Dataset (`SCORE_DATASET_RUN_ID`) đã publish từ đĩa. Chi tiết cấu hình
run ID nằm trong [API Implementation Evidence](customer_insight_api_implementation.md).

> Local demo **không** phải deployment, và hosted demo ở [§2 Base URL](#2-base-url)
> cũng **không** phải production deployment.

---

## Tài liệu liên quan

- [API Specification](customer_insight_api_spec.md) — `S2-ANL-01`.
- [API Implementation Evidence](customer_insight_api_implementation.md) — `S2-ANL-02`.
- [Segmentation Rule Definition](../vuong020304/segmentation_rule_definition.md) — `S2-DOC-02`.
- [Score Formula](score_formula.md) — `S2-DOC-03`.
