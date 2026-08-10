# S2-ANL-01 — Customer Insight API Specification (Sprint 2)

| Field | Value |
|---|---|
| **Task** | `S2-ANL-01` — Đặc tả API contract cho profile, segment, score và danh sách segment |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Reviewer** | Cao Đặng Quốc Vương (API explanation & ý nghĩa nghiệp vụ); Nguyễn Khánh Toàn (nguồn dữ liệu & khả năng tái lập) |
| **Status** | `APPROVED DRAFT — Lead decisions recorded` |
| **Spec version** | `sprint2-insight-api-v1` |
| **Phụ thuộc** | Customer Profile (`S1-C360-02`), Customer Feature Dataset (`S1-ANL-02`), Segmentation Framework (`S2-C360-01`), Score Formula (`S2-DOC-03`, `sprint2-score-rfm-v1`) |
| **Được triển khai bởi** | `S2-ANL-02` (Customer Insight API), sau khi `S2-DATA-03` phát hành Customer Score Dataset |

> ### Phạm vi phê duyệt
> Đây là API contract approved draft cho Sprint 2. Tài liệu không triển khai service,
> route, dashboard, mock server hay scoring pipeline; implementation thuộc
> `S2-ANL-02`. Tài liệu không dùng, sửa hay ghi đè `team-c-api-contract/openapi.yaml` —
> đó là contract Sprint 3 cho `/v1/customer/{id}/summary` và `/recommendation`.

---

## 1. Mục tiêu và phạm vi

Đặc tả bốn endpoint Insight API để **consumer nội bộ (Marketing, CRM, Dashboard) và
Team C hoặc downstream consumer được chỉ định trong `S2-INT-01`** tra cứu profile,
segment và score của một customer, cùng danh mục segment chính thức. Contract phục
vụ bốn quyết định kinh doanh: voucher targeting, upsell, churn risk, VIP
identification. Phần recommendation và versioned `/v1` contract là phạm vi Sprint 3.

**Bốn endpoint Sprint 2:**

1. `GET /customer/{id}/profile`
2. `GET /customer/{id}/segment`
3. `GET /customer/{id}/score`
4. `GET /segments`

**Ngoài phạm vi:** recommendation, `/v1/...` versioned contract, authentication/
authorization chi tiết, phân trang danh mục, và mọi threshold/rule cụ thể của 6
segment (thuộc `S2-C360-02` / `S2-C360-03`).

---

## 2. Quy ước chung (áp dụng cho mọi endpoint)

### 2.1. Base path và versioning

- Sprint 2 dùng path **không versioned** đúng theo Sprint Book: `/customer/{id}/...`
  và `/segments`.
- Đây **không** phải `/v1` contract của Sprint 3. Việc hợp nhất/thêm tiền tố phiên
  bản sẽ do Sprint 3 (`S3`) xử lý khi gộp vào API v1.0; xem §8.

### 2.2. Path parameter `{id}` và validation

| Tham số | Vị trí | Kiểu | Ràng buộc | Lỗi nếu vi phạm |
|---|---|---|---|---|
| `id` | path | integer | Số nguyên dương (`>= 1`), khớp `customer_id` canonical (`S1-C360-02`) | `400` nếu id có mặt nhưng không phải số nguyên dương hợp lệ (vd `abc`, `-3`, `1.5`) |

- `id` **hợp lệ về định dạng nhưng không tồn tại** → `404` (phân biệt rõ với `400`).
- `customer_id` là khóa canonical; **không** cho phép tra cứu bằng email/phone
  (quy tắc `S1-C360-02`: không thay `customer_id` bằng email/phone).

### 2.3. Response envelope thống nhất

Mọi response (thành công và lỗi) dùng chung envelope:

```json
{
  "data":  { },
  "meta":  { },
  "error": null
}
```

- `data`: payload nghiệp vụ khi thành công; `null` khi lỗi.
- `meta`: metadata snapshot/diễn giải (xem §2.6); luôn có mặt.
- `error`: `null` khi thành công; object theo §2.5 khi lỗi.

### 2.4. HTTP status codes tối thiểu

| Code | Ý nghĩa | Áp dụng |
|---|---|---|
| `200 OK` | Thành công | Mọi endpoint |
| `400 Bad Request` | `id` sai định dạng | 3 endpoint `/customer/{id}/...` |
| `404 Not Found` | Không tìm thấy customer | 3 endpoint `/customer/{id}/...` |
| `409 Conflict` | Customer tồn tại nhưng Score Dataset chưa sẵn sàng | `/segment`, `/score` |
| `500 Internal Server Error` | Lỗi máy chủ không lường trước | Mọi endpoint |

`GET /segments` **không** có `{id}` nên chỉ dùng `200` và `500` (không `400`/`404`
theo customer).

### 2.5. Error object

Khi lỗi, `data = null` và `error` có cấu trúc:

| Field | Kiểu | Bắt buộc | Ý nghĩa |
|---|---|---|---|
| `code` | string (enum) | Có | Mã lỗi ổn định: `INVALID_CUSTOMER_ID`, `CUSTOMER_NOT_FOUND`, `SCORE_NOT_READY`, `INTERNAL_ERROR` |
| `message` | string | Có | Mô tả người-đọc-được, **không** lộ chi tiết nội bộ (stack trace, query, path hệ thống) |
| `customer_id` | integer \| null | Không | Thường echo lại id đã yêu cầu nếu parse được; có thể `null` với lỗi cấp snapshot (vd Score Dataset chưa sẵn sàng/corrupt), hoặc khi id không parse được |

Quy tắc lỗi:
- Không trả dữ liệu cũ (stale) dưới dạng response thành công khi nguồn chưa sẵn sàng.
- Không lộ tồn tại/không tồn tại của dữ liệu nhạy cảm qua thông điệp lỗi khác nhau
  ngoài mức cần thiết (`404` dùng một thông điệp trung tính).

### 2.6. Metadata snapshot (`meta`)

| Field | Kiểu | Có ở endpoint | Ý nghĩa |
|---|---|---|---|
| `as_of_date` | string `YYYY-MM-DD` \| null | Tất cả | Ngày chốt snapshot của dữ liệu trả về; giá trị hợp lệ ở `200`, có thể `null` ở `500` khi không truy xuất được snapshot |
| `data_version` | string \| null | Tất cả | Phiên bản định nghĩa/contract sinh dữ liệu (vd `"sprint1"`); giá trị hợp lệ ở `200`, có thể `null` ở `500` |
| `run_id` | string \| null | Mọi endpoint customer | Định danh snapshot: `/profile` dùng `SOURCE_RUN_ID`; `/segment` và `/score` dùng `SCORE_DATASET_RUN_ID`. Bắt buộc ở response `200`, có thể `null` ở `500` |
| `generated_at` | string ISO 8601 | Tất cả (không bao giờ `null`) | Thời điểm server tạo response (không thay `as_of_date`) |
| `segment_catalog_version` | string \| null | Chỉ `/segments` | Phiên bản danh mục segment; bám theo approved-draft Rule Definition (`S2-C360-02`), hiện `s2-segmentation-draft-v1`; giá trị hợp lệ ở `200`, có thể `null` ở `500` |

`as_of_date`, `data_version`, `run_id` của cùng một customer phải nhất quán giữa
`/segment` và `/score` (cùng snapshot).

**`meta` khi lỗi:** `meta` **luôn là object** và **luôn có `generated_at`**. Khi dữ
liệu/snapshot chưa truy xuất được do lỗi server (`500`), các metadata phụ thuộc
nguồn — `as_of_date`, `data_version`, `run_id`, `segment_catalog_version` — có thể là
`null`. Khi response thành công (`200`), các metadata áp dụng phải có giá trị hợp lệ
như contract. Không để `meta` thiếu key một cách ngầm định: response `500` liệt kê
đủ các key áp dụng cho endpoint đó, với giá trị `null` nếu chưa truy xuất được.

### 2.7. Quy tắc PII(Personally Identifiable Information) / dữ liệu nhạy cảm

- **Không bao giờ** trả `email`, `phone`, `birthday`/ngày sinh đầy đủ qua bất kỳ
  endpoint Insight nào — không cần thiết cho voucher/upsell/churn/VIP.
- Chỉ trả field nhận dạng tối thiểu (`customer_id`, `name`) và thuộc tính nhân khẩu
  ít nhạy cảm (`gender`, `nationality`) phục vụ diễn giải segment.
- `name` không mask trong approved draft vì contract chỉ dành cho consumer nội bộ
  (CRM/Marketing/Dashboard); public exposure và access control thuộc phạm vi Sprint 3.
- Error/log không được chứa PII.

---

## 3. `GET /customer/{id}/profile`

### 3.1. Mục đích

Trả **profile nhận dạng đã chuẩn hóa** cùng **một tập feature/metric nghiệp vụ**
của customer để consumer hiển thị và làm ngữ cảnh cho segment/score. Phân tách rõ
khối `profile` (identity, nguồn Customer Profile `S1-C360-02`) và khối `features`
(metric, nguồn Customer Feature Dataset `S1-ANL-02`).

### 3.2. Parameters & validation

- Path: `id` (integer dương) — §2.2.
- Query: không có.

### 3.3. Status codes

`200` · `400` (id sai) · `404` (không tồn tại) · `500`.

### 3.4. Schema field-by-field

**`data`** (cấp trên cùng):

| Field | Kiểu | Nullable | Ý nghĩa | Nguồn |
|---|---|---|---|---|
| `feature_availability` | string (enum) | Không | `"AVAILABLE"` = `features` có dữ liệu hợp lệ từ snapshot; `"UNAVAILABLE_PREVALIDATION"` = Customer Profile tồn tại nhưng feature row không đủ điều kiện/đã bị pre-validation quarantine | `S2-DATA-01` |
| `profile` | object | Không | Khối identity (chi tiết dưới) | `S1-C360-02` |
| `features` | object \| null | Có | Khối metric (chi tiết dưới) khi `feature_availability = "AVAILABLE"`; **`null`** khi `"UNAVAILABLE_PREVALIDATION"` | `S1-ANL-02` |

Không dùng `null`/`0` bên trong `features` để ngầm biểu diễn "feature không phục vụ
được", vì `null`/`0` có thể là giá trị nghiệp vụ hợp lệ. Trạng thái không phục vụ
được **chỉ** thể hiện qua `feature_availability` + `features = null`.

**`data.profile`** (identity — nguồn `S1-C360-02`):

| Field | Kiểu | Nullable | Ý nghĩa | Nguồn |
|---|---|---|---|---|
| `customer_id` | integer | Không | Khóa canonical | `Customer Profile.customer_id` |
| `name` | string | Không | Tên hiển thị (PII, xem §2.7) | `Customer Profile.name` |
| `gender` | string | Có | Giới tính | `Customer Profile.gender` |
| `nationality` | string | Có | Quốc tịch | `Customer Profile.nationality` |
| `created_at` | string ISO 8601 | Không | Thời điểm tạo hồ sơ (tenure) | `Customer Profile.created_at` |
| `updated_at` | string ISO 8601 | Không | Cập nhật hồ sơ gần nhất | `Customer Profile.updated_at` |

> **Loại trừ có chủ đích:** `email`, `phone`, `birthday` **không** xuất hiện (PII
> không cần thiết cho Insight).

**`data.features`** (metric — nguồn `S1-ANL-02`; phân biệt với profile):

| Field | Kiểu | Nullable | Ý nghĩa | Nguồn |
|---|---|---|---|---|
| `booking_count` | integer | Không (default `0`) | Số booking hợp lệ (Booking Count Scope) | `booking_count` |
| `total_revenue` | string(Decimal) | Không (default `"0"`) | Doanh thu USD (Paid Transaction Scope) | `total_revenue` |
| `avg_spending` | string(Decimal) | Có | Chi tiêu trung bình/booking hợp lệ | `avg_spending` |
| `last_booking_date` | string `YYYY-MM-DD` | Có | Ngày booking gần nhất | `last_booking_date` |
| `days_since_last_booking` | integer | Có | Số ngày kể từ booking gần nhất (`null` hợp lệ) | `days_since_last_booking` |
| `favorite_hotel_id` | integer | Có | Hotel hay đặt (Completed Booking Scope) | `favorite_hotel_id` |
| `favorite_location` | string | Có | Thành phố của favorite hotel | `favorite_location` |

### 3.5. Success example (`200`)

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

### 3.6. Error example (`404`)

```json
{
  "data": null,
  "meta": {
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "run_id": null,
    "generated_at": "2026-07-23T09:00:00+00:00"
  },
  "error": {
    "code": "CUSTOMER_NOT_FOUND",
    "message": "No customer found for the requested id.",
    "customer_id": 999999
  }
}
```

---

## 4. `GET /customer/{id}/segment`

### 4.1. Mục đích

Trả **segment duy nhất** của customer cùng **điểm tổng `customer_score`** và thông
tin giải thích/truy vết. Mỗi customer hợp lệ thuộc **đúng một** trong sáu segment
chính thức. Endpoint này cho consumer tra cứu nhanh "segment + điểm tổng" trong một
lần gọi; muốn xem breakdown Recency/Frequency/Monetary, `engagement_score`,
`score_basis` và `formula_version` thì dùng `/customer/{id}/score` (§5).

### 4.2. Parameters & validation

- Path: `id` (integer dương) — §2.2. Query: không có.

### 4.3. Status codes

`200` · `400` · `404` · `409` · `500`.

### 4.4. Schema field-by-field (`data`)

| Field | Kiểu | Nullable | Ý nghĩa | Nguồn |
|---|---|---|---|---|
| `customer_id` | integer | Không | Khóa canonical | Customer Score Dataset (`S2-DATA-03`) |
| `segment` | string (enum 6) | Không | Một trong `VIP`, `High Value`, `Potential`, `New Customer`, `Inactive`, `Churn Risk` | `segment` (từ `S2-C360-03`) |
| `customer_score` | integer `0..100` | Không | Điểm tổng RFM-only đã chuẩn hóa (headline score), echo nguyên giá trị từ cùng row Customer Score Dataset mà `/score` đọc; breakdown R/F/M nằm ở `/score` | Customer Score Dataset (`S2-DATA-03`); công thức `S2-DOC-03` |
| `secondary_flags` | array\<"VIP"> | Không (giá trị `[]` hoặc `["VIP"]`) | Cờ phụ **không quyết định**; không thay đổi `segment` chính | `S2-C360-03` |
| `rule_id` | string | Không | Định danh rule quyết định segment (vd fallback `SEG_POTENTIAL_FALLBACK`) | `S2-C360-03` |
| `rule_version` | string | Không | Phiên bản rule segmentation | `S2-C360-02/03` |
| `explanation` | string | Không | Câu giải thích người-đọc-được vì sao ra segment (field/rule/precedence hoặc fallback) | `S2-C360-03` |
| `as_of_date` | string `YYYY-MM-DD` | Không | Snapshot | Customer Score Dataset |
| `data_version` | string | Không | Phiên bản dữ liệu | Customer Score Dataset |

- `segment` **chỉ** nhận đúng sáu giá trị chính thức; không trả danh sách, giá trị
  ngoài enum, hay `null`.
- `Potential` là **fallback cho customer hợp lệ** chưa khớp rule chuyên biệt — **không**
  phải nơi chứa dữ liệu lỗi/quarantine. Customer bị quarantine **không** xuất hiện ở
  endpoint này dưới dạng segment; họ trả `404` hoặc được xử lý theo §9, không bị ép
  vào `Potential`.
- `explanation` chỉ diễn giải ở mức Rule Definition approved draft (`S2-C360-02`,
  `s2-segmentation-draft-v1`) đã duyệt; không nhúng threshold chi tiết vượt quá đó.
  `rule_id`, `explanation`, `secondary_flags` thực tế do logic runtime `S2-C360-03`
  sinh.
- Customer tồn tại nhưng chưa có row trong Customer Score Dataset trả `409` với
  `error.code = "SCORE_NOT_READY"`; không dùng `404` để nhầm với customer không tồn tại.
- `customer_score` là **điểm tổng** giống hệt giá trị `/score` trả cho cùng customer
  (cùng snapshot, cùng row Customer Score Dataset), là integer trong `0..100`, không
  null. Theo formula version hiện hành (`sprint2-score-rfm-v1`) điểm này là **RFM-only**;
  `engagement_score` deferred và **chỉ** xuất hiện trong `/score` (hiện `null`).
  `/segment` **không** trả breakdown R/F/M, `score_basis` hay `formula_version` — đó là
  phần riêng của `/score` (§5). Thay đổi chỉ bổ sung field response; route, envelope và
  error code không đổi. Vì vậy thay đổi tương thích ngược với consumer bỏ qua field chưa
  biết. Consumer dùng schema strict/đóng (ví dụ `additionalProperties: false`) cần cập
  nhật schema để chấp nhận `customer_score`.

### 4.5. Success example (`200`)

```json
{
  "data": {
    "customer_id": 1001,
    "segment": "VIP",
    "customer_score": 94,
    "secondary_flags": [],
    "rule_id": "SEG_VIP",
    "rule_version": "s2-segmentation-draft-v1",
    "explanation": "Đạt rule VIP theo S2-C360-02; không có rule precedence cao hơn khớp.",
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

> `rule_version = "s2-segmentation-draft-v1"` khớp Rule Definition hiện hành
> (`docs/sprint2/vuong020304/segmentation_rule_definition.md` và
> `segmentation_rules_draft.yaml`) — đây là **approved draft**, chưa phải production
> rule version. `segment`, `rule_id`, `explanation` trong ví dụ là minh họa cấu
> trúc; giá trị thực do `S2-C360-03` sinh, tài liệu này không tự chốt rule VIP.

### 4.6. Error example (`400`)

```json
{
  "data": null,
  "meta": {
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "run_id": null,
    "generated_at": "2026-07-23T09:00:00+00:00"
  },
  "error": {
    "code": "INVALID_CUSTOMER_ID",
    "message": "Customer id must be a positive integer.",
    "customer_id": null
  }
}
```

---

## 5. `GET /customer/{id}/score`

### 5.1. Mục đích

Trả **bộ điểm RFM + Engagement** và `customer_score` tổng của customer theo
`sprint2-score-rfm-v1` (`S2-DOC-03`). Ở scope hiện tại (RFM-only), Engagement được
hoãn: `engagement_score = null`.

### 5.2. Parameters & validation

- Path: `id` (integer dương) — §2.2. Query: không có.

### 5.3. Status codes

`200` · `400` · `404` · `409` · `500`.

### 5.4. Schema field-by-field (`data`)

| Field | Kiểu | Nullable | Ý nghĩa | Nguồn |
|---|---|---|---|---|
| `customer_id` | integer | Không | Khóa canonical | Customer Score Dataset (`S2-DATA-03`) |
| `recency_score` | integer `1..5` | Không | Điểm Recency | `S2-DOC-03` §3.2 |
| `frequency_score` | integer `1..5` | Không | Điểm Frequency | `S2-DOC-03` §3.2 |
| `monetary_score` | integer `1..5` | Không | Điểm Monetary (USD-only) | `S2-DOC-03` §3.2 |
| `engagement_score` | integer \| null | **Luôn `null`** | Deferred by scope-change | `S2-DOC-03` §4 |
| `customer_score` | integer `0..100` | Không | Điểm tổng chuẩn hóa, `ROUND_HALF_UP` | `S2-DOC-03` §5 |
| `score_basis` | string | Không | **Luôn `"RFM_ONLY"`** | `S2-DOC-03` §4 |
| `active_components` | array\<string\> | Không | **Luôn `["R","F","M"]`** | `S2-DOC-03` §4 |
| `formula_version` | string | Không | **Luôn `"sprint2-score-rfm-v1"`** | `S2-DOC-03` |
| `as_of_date` | string `YYYY-MM-DD` | Không | Snapshot | Customer Score Dataset |
| `data_version` | string | Không | Phiên bản dữ liệu | Customer Score Dataset |

Ràng buộc scope hiện tại (bất biến cho tới khi có formula version mới):
`engagement_score = null`, `score_basis = "RFM_ONLY"`, `active_components = ["R","F","M"]`,
`formula_version = "sprint2-score-rfm-v1"`; `customer_score` là integer trong `0..100`.

### 5.5. Success example (`200`)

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

> `customer_score = 83` khớp worked example `S2-DOC-03` §7 (customer 1001). Đây là
> giá trị approved-draft minh họa contract, **không** phải bằng chứng production —
> dữ liệu thực do `S2-ANL-02` phục vụ sau khi `S2-DATA-03` chạy.

### 5.6. Error example (`404`)

```json
{
  "data": null,
  "meta": {
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "generated_at": "2026-07-23T09:00:00+00:00"
  },
  "error": {
    "code": "CUSTOMER_NOT_FOUND",
    "message": "No customer found for the requested id.",
    "customer_id": 999999
  }
}
```

---

## 6. `GET /segments`

### 6.1. Mục đích

Trả **danh mục sáu segment chính thức** cùng metadata diễn giải (vai trò nghiệp vụ,
precedence, fallback). Đây là **danh mục tra cứu**, **không** phải Segment
Distribution (số lượng/tỷ lệ customer) của Dashboard (`S2-ANL-03`).

### 6.2. Parameters & validation

- Không có path/query parameter.

### 6.3. Status codes

`200` · `500` (không `400`/`404` theo customer — §2.4).

### 6.4. Schema field-by-field

**`data.segments`** — mảng đúng **6** phần tử:

| Field | Kiểu | Nullable | Ý nghĩa | Nguồn |
|---|---|---|---|---|
| `segment` | string (enum 6) | Không | Tên segment chính thức | `S2-C360-01` |
| `precedence_rank` | integer `1..6` | Không | Thứ tự precedence (1 = ưu tiên nhất) | `S2-C360-01` §5 |
| `is_fallback` | boolean | Không | `true` chỉ cho `Potential` | `S2-C360-01` §5.2 |
| `business_role` | string | Không | Vai trò nghiệp vụ (mô tả, **không** kèm threshold) | `S2-C360-01` §2 |

### 6.5. Success example (`200`)

```json
{
  "data": {
    "segments": [
      { "segment": "Churn Risk",  "precedence_rank": 1, "is_fallback": false, "business_role": "Khách có dấu hiệu rời bỏ, ưu tiên giữ chân." },
      { "segment": "VIP",         "precedence_rank": 2, "is_fallback": false, "business_role": "Khách giá trị/gắn bó cao, ưu tiên chăm sóc." },
      { "segment": "High Value",  "precedence_rank": 3, "is_fallback": false, "business_role": "Giá trị cao nhưng chưa đạt VIP." },
      { "segment": "New Customer","precedence_rank": 4, "is_fallback": false, "business_role": "Khách mới theo tín hiệu lifecycle được xác nhận." },
      { "segment": "Inactive",    "precedence_rank": 5, "is_fallback": false, "business_role": "Từng hoạt động nhưng đã ngừng theo rule chính thức." },
      { "segment": "Potential",   "precedence_rank": 6, "is_fallback": true,  "business_role": "Fallback cho customer hợp lệ chưa khớp rule chuyên biệt." }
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

### 6.6. Error example (`500`)

`meta` vẫn liệt kê đủ các key áp dụng cho `/segments`; key phụ thuộc nguồn để `null`
khi chưa truy xuất được (theo §2.6):

```json
{
  "data": null,
  "meta": {
    "as_of_date": null,
    "data_version": null,
    "segment_catalog_version": null,
    "generated_at": "2026-07-23T09:00:00+00:00"
  },
  "error": {
    "code": "INTERNAL_ERROR",
    "message": "Segment catalog is temporarily unavailable.",
    "customer_id": null
  }
}
```

- Danh mục **chỉ** gồm sáu segment; không thêm `Unknown`/`Unclassified`.
- **Không** nhúng threshold/rule condition trong danh mục này; threshold nằm ở Rule
  Definition (`S2-C360-02`, approved draft `s2-segmentation-draft-v1`), còn logic
  runtime đã được triển khai và kiểm thử trong `S2-C360-03`.

---

## 7. Mapping endpoint → nguồn dữ liệu → task cung cấp

| Endpoint | Nguồn dữ liệu dự kiến | Task cung cấp dữ liệu |
|---|---|---|
| `GET /customer/{id}/profile` | Customer Profile (identity) + Customer Feature Dataset (features), cùng `customer_id`/`as_of_date`/`data_version`; `feature_availability` theo trạng thái pre-validation | `S1-C360-02`, `S1-ANL-02`, `S2-DATA-01` |
| `GET /customer/{id}/segment` | Customer Score Dataset (`segment`, `customer_score`, `rule_id`, `rule_version`, `explanation`) | `S2-C360-03` (logic segment) + `S2-DATA-02` (`customer_score`) → `S2-DATA-03` (phát hành dataset) |
| `GET /customer/{id}/score` | Customer Score Dataset (điểm R/F/M, `customer_score`, `score_basis`, ...) | `S2-DATA-02` (scoring) → `S2-DATA-03` (phát hành dataset); công thức `S2-DOC-03` |
| `GET /segments` | Danh mục segment tĩnh + metadata | `S2-C360-01` (tập segment, precedence, fallback) |

---

## 8. Known limitations / dependencies

- **`S2-ANL-02` dùng output của `S2-DATA-03`:** hai endpoint `/segment` và `/score`
  chỉ đọc Customer Score Dataset cuối cùng; API implementation đã được triển khai và
  kiểm thử. `/profile` đọc identity từ Customer Profile và features từ Customer Feature
  Dataset cùng snapshot. Bằng chứng hiện tại dùng artifact đã publish trong workspace;
  production deployment và production data availability vẫn nằm ngoài phạm vi tài liệu này.
- **Score scope là RFM-only:** `engagement_score` luôn `null` cho tới khi có
  behavioral input + formula version mới (`S2-DOC-03` §4). Contract giữ field
  `engagement_score` để không phải đổi schema khi Engagement được bật sau này.
- **Segment rule ở trạng thái approved draft:** Rule Definition, threshold và
  `secondary_flags` đã có approved draft (`segmentation_rule_definition.md` +
  `segmentation_rules_draft.yaml`, version `s2-segmentation-draft-v1`); runtime
  `S2-C360-03` đã triển khai và kiểm thử. Đây **chưa** phải production rule cho tới
  khi hoàn thành các dependency/validation nêu trong Rule Definition.
- **`/profile` feature availability:** khi feature row bị pre-validation quarantine,
  response trả `feature_availability = "UNAVAILABLE_PREVALIDATION"` và `features = null`;
  consumer phải kiểm `feature_availability` trước khi đọc `features`.
- **Versioning path:** Sprint 2 dùng path không versioned. Việc hợp nhất vào
  `/v1/...` (cùng `team-c-api-contract/openapi.yaml`) là việc của Sprint 3, không
  thực hiện ở đây.
- **AuthN/AuthZ, rate limit, API pagination:** ngoài phạm vi Sprint 2. Dashboard có
  pagination cục bộ cho VIP List, nhưng API không cung cấp pagination.
- **Đối soát:** tính nhất quán số liệu API ↔ dataset ↔ Dashboard được kiểm ở
  `S2-ANL-04`, không thuộc contract này.

---

## 9. Xử lý customer không đủ điều kiện / quarantine

- Customer bị pre-validation loại/quarantine (`S2-DATA-01`) **không** có segment/score
  hợp lệ trong Customer Score Dataset → endpoint `/segment` và `/score` trả `404`
  (không ép vào `Potential`, không trả score giả).
- Customer Profile tồn tại, không bị quarantine, nhưng Customer Score Dataset chưa có
  row tương ứng → `/segment` và `/score` trả `409 Conflict` với
  `error.code = "SCORE_NOT_READY"`; không dùng `404` vì customer hợp lệ đã tồn tại.
- `/profile` vẫn có thể trả `profile` identity nếu Customer Profile tồn tại, nhưng
  khi feature row bị pre-validation loại/quarantine thì
  `feature_availability = "UNAVAILABLE_PREVALIDATION"` và `features = null`. **Không**
  dùng `null`/`0` bên trong `features` để ngầm biểu diễn trạng thái quarantine (tránh
  biến dữ liệu lỗi thành giá trị nghiệp vụ hợp lệ); **không** trả số liệu bịa hoặc
  stale.
- Không dùng thông điệp lỗi để lộ lý do quarantine chi tiết ra ngoài.

---

## 10. Checklist đối chiếu acceptance criteria `S2-ANL-01`

Acceptance criteria (`BACKLOG/SPRINT_2_SEGMENTATION_INSIGHT.md`, `S2-ANL-01`):

- [x] Đặc tả đủ 4 endpoint: `/customer/{id}/profile`, `/customer/{id}/segment`, `/customer/{id}/score`, `/segments` (§3–§6).
- [x] Mỗi endpoint có path/query params, kiểu dữ liệu và validation (§2.2, từng §.2).
- [x] Status codes: `200`, `400` (id sai), `404` (không tìm thấy), `409 SCORE_NOT_READY`; `/segments` chỉ status phù hợp (`200`/`500`) (§2.4).
- [x] Response envelope thống nhất (§2.3) + schema field-by-field (tên, kiểu, nullable, ý nghĩa, nguồn).
- [x] JSON example thành công và lỗi cho từng endpoint.
- [x] `/segment` có `customer_id`, `segment`, `customer_score`, `secondary_flags`, `rule_id`, `rule_version`, `explanation`, `as_of_date`, `data_version`; `segment` enum 6 giá trị; `customer_score` integer 0–100 khớp `/score`; `Potential` là fallback (§4).
- [x] `/score` có `customer_id`, R/F/M + `engagement_score`, `customer_score`, `score_basis`, `active_components`, `formula_version`, `as_of_date`, `data_version`; đúng scope RFM-only; `customer_score` integer 0–100 (§5).
- [x] `/segments` chỉ trả 6 segment + metadata; không phải Segment Distribution; không gắn threshold chưa duyệt (§6).
- [x] Quy tắc PII/nhạy cảm: không lộ email/phone/birthday (§2.7, §3).
- [x] Metadata snapshot `as_of_date`, `data_version`, và `run_id` khi lấy từ Customer Score Dataset (§2.6).
- [x] Mapping endpoint → nguồn dữ liệu → task cung cấp (§7).
- [x] Known limitations/dependencies: `S2-ANL-02` dùng output `S2-DATA-03`; production
  deployment/data availability vẫn là giới hạn đã nêu (§8).
- [x] Lead/Reviewer đã duyệt các quyết định contract; implementation vẫn thuộc `S2-ANL-02`.

---

## 11. Các quyết định đã duyệt

| Quyết định | Approved choice |
|---|---|
| PII `name` | Không mask trong approved draft cho consumer nội bộ CRM/Marketing/Dashboard; public exposure và access control để Sprint 3 xử lý. |
| Nguồn `/profile` | Identity từ Customer Profile; features trực tiếp từ Customer Feature Dataset cùng `customer_id`, `as_of_date`, `data_version`. Segment/score chỉ đọc Customer Score Dataset. |
| `secondary_flags` | Enum cố định: `[]` hoặc `["VIP"]`; không mở `array<string>` tùy ý. |
| Versioning | API spec `sprint2-insight-api-v1`; segmentation `s2-segmentation-draft-v1`; score `sprint2-score-rfm-v1`. |
| Customer tồn tại nhưng chưa có Score Dataset | Customer bị quarantine trả `404`; customer hợp lệ nhưng dataset chưa phát hành trả `409 SCORE_NOT_READY`. |
