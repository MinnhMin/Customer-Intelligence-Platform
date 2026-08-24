**Customer Segmentation & Insight Engine**

Mentor Report \| Team B - Customer Intelligence Platform

| **MỤC TIÊU** | **KẾT QUẢ** |
|---|---|
| Chuyển Customer 360 Sprint 1 thành Customer Segmentation, RFM-only Score, Customer Insight API và Dashboard có thể giải thích, đối soát và tái lập. | Customer Score Dataset, Validation Report, bốn Insight API endpoint, Dashboard ba khu vực và evidence tích hợp đầu-cuối. |
| **KIỂM CHỨNG NỘI BỘ**<br>16/16 task bắt buộc DONE<br>100/100 customer hợp lệ<br>512 passed | **GIỚI HẠN**<br>Acceptance và deployment demo dùng synthetic fixture; chưa xác nhận Team A production hoặc Team C tích hợp production. |

# Tổng quan Customer Segmentation & Insight Engine

## 1. Bối cảnh bài toán hotel/travel

Hành vi đặt phòng tạo Customer Profile, Booking, Hotel và Transaction. Sprint 1
đã chuẩn hóa các nguồn này thành Customer Profile, Customer Feature Dataset và
Data Quality Report. Sprint 2 không tạo hệ thống booking mới; Sprint biến dữ liệu
đó thành insight có thể phục vụ các quyết định kinh doanh:

- **Voucher targeting:** chọn nhóm phù hợp thay vì gửi ưu đãi đại trà.
- **Upsell:** nhận diện customer có giá trị hoặc tiềm năng.
- **Churn prevention:** ưu tiên customer có nguy cơ rời bỏ.
- **VIP identification:** nhận diện customer cần chính sách chăm sóc riêng.

Output phải giải thích được rule/score đã áp dụng, gắn cùng snapshot metadata và
khớp giữa dataset, API, Dashboard. Một con số chỉ hiển thị trên Dashboard nhưng
không truy vết được về snapshot/rule không được coi là output Sprint 2 hợp lệ.

## 2. Customer Segmentation & Insight Engine làm nhiệm vụ gì?

Team B nhận Customer Profile, Feature Dataset, Business Definition và Data
Quality Report đã quản lý phiên bản từ Sprint 1. Pipeline chỉ xử lý row đủ điều
kiện, tính RFM-only score và segmentation độc lập trên cùng snapshot, rồi kết hợp
hai output thành Customer Score Dataset. API và Dashboard chỉ đọc artifact đã
publish, không tự tính lại score hay segment.

| Lớp | Trách nhiệm | Output chính |
|---|---|---|
| Sprint 1 Customer 360 | Cung cấp identity, feature, DQ và metadata nguồn. | Customer Profile, Feature Dataset, DQ Report. |
| Pre-validation | Phát hiện row không đủ điều kiện trước scoring/segmentation. | Eligible list, excluded list và audit reasons. |
| Scoring + Segmentation | Tính R/F/M và gán đúng một primary segment. | Score, rule ID/version, flags, explanation. |
| Customer Score Dataset | Kết hợp hai luồng trên cùng snapshot. | Nguồn chuẩn cho API, Dashboard và đối soát. |
| API + Dashboard | Cung cấp tra cứu và tổng hợp read-only. | Profile/segment/score, KPI và VIP List. |
| Reconciliation | So sánh ba consumer với artifact nguồn. | Sáu check PASS/FAIL có differences truy vết được. |

## 3. Luồng dữ liệu giữa các team

```text
User/Web/App
  -> Team A APIs và data source
  -> Team B Sprint 1 Customer 360
     -> Customer Profile + Customer Feature Dataset + DQ Report
  -> Sprint 2 pre-validation
  -> RFM-only scoring      +      rule-based segmentation
  -> Customer Score Dataset + Validation Report
  -> Customer Insight API + Dashboard
  -> Team C hoặc designated downstream consumer
```

Segmentation và scoring không là input trực tiếp của nhau. Cả hai đọc Customer
Feature Dataset đã qua pre-validation và gặp nhau ở Customer Score Dataset. Điều
này ngăn việc một luồng dùng output không cùng `as_of_date`, `data_version` hoặc
source run của luồng kia.

## 4. Demo các output của Sprint 2

### 4.1. Pre-validation và Customer Score Dataset

Acceptance fixture ngày `2026-08-10` tạo 100 Customer Score Dataset row từ 100
customer, 100 booking, 100 paid USD transaction và 15 hotel reference. Snapshot
dùng `as_of_date=2026-07-23`, `data_version=sprint1`.

```json
{
  "status": "COMPLETE",
  "validation_status": "PASS",
  "counts": {
    "input_row_count": 100,
    "valid_count": 100,
    "rejected_count": 0,
    "quarantined_count": 0
  }
}
```

Mỗi row hợp lệ trong Customer Score Dataset có `customer_id`, `segment`,
`rule_id`, `rule_version`, `secondary_flags`, `explanation`, `as_of_date`,
`data_version`, R/F/M score, `engagement_score`, `customer_score`, `score_basis`,
`active_components` và `formula_version`.

### 4.2. Segmentation explanation

Ví dụ customer có `booking_count=5`, recency 10 ngày, `R=5`, `F=4`, `M=4` và
`rfm_sum=13` nhận kết quả:

```json
{
  "segment": "VIP",
  "rule_id": "SEG_VIP",
  "rule_version": "s2-segmentation-draft-v1",
  "secondary_flags": [],
  "explanation": "Customer đạt RFM sum 13, M score 4, frequency 5 và recency 10 ngày; đủ điều kiện VIP."
}
```

### 4.3. Customer Insight API

API cung cấp bốn endpoint read-only:

| Endpoint | Nội dung |
|---|---|
| `GET /customer/{id}/profile` | Profile và feature availability. |
| `GET /customer/{id}/segment` | Primary segment, score tổng, rule và explanation. |
| `GET /customer/{id}/score` | Breakdown R/F/M và metadata formula. |
| `GET /segments` | Catalog sáu segment chính thức. |

Response thành công dùng envelope `data`, `meta`, `error`; `meta` giữ
`as_of_date`, `data_version`, `run_id` và `generated_at`.

### 4.4. Dashboard

Dashboard read-only hiển thị Segment Distribution, Revenue Distribution và VIP
List. Sidebar giữ `run_id`, `source_run_id`, `as_of_date`, `data_version` và thời
điểm refresh để người xem biết đang đọc snapshot nào.

### 4.5. Demo một customer đầu-cuối

Customer `1` trong deployment synthetic có `booking_count=5`,
`total_revenue="300.00"`, `avg_spending="60.00"`, recency 10 ngày. Score là
`R=5`, `F=4`, `M=4`; công thức RFM-only trả `customer_score=83`. Rule `SEG_VIP`
khớp và `/customer/1/segment`, `/customer/1/score` cùng trả snapshot
`render-demo-score-v1`. Customer này có mặt trong VIP List của Dashboard.

Demo chứng minh đường đi từ feature đến consumer; toàn bộ customer, tên và PII
trong bundle public đều là synthetic/đã khử nhạy cảm.

## 5. Phạm vi đã kiểm chứng

| Hạng mục | Trạng thái | Bằng chứng hoặc giới hạn |
|---|---|---|
| Sáu segment, precedence, fallback và explanation | Đã validate | 8 scenario business, unit/contract tests. |
| RFM-only scoring và Score Dataset | Đã validate | Formula version, pre-validation, checksum và Validation Report. |
| API, Dashboard và reconciliation | Đã validate nội bộ | Fixture 100 customer, 6/6 reconciliation check PASS. |
| Deployment demo | Đã smoke test | Render health/API request dùng synthetic artifact. |
| Team A live API và data distribution | Chưa validate | Acceptance dùng Team A-compatible HTTP mock. |
| Team C production consumer | Chưa validate | Chỉ có designated downstream HTTP consumer. |
| Rule/score production threshold | Chưa validate | Approved draft cần sensitivity analysis trên dữ liệu thật. |

# Luồng năm Epic

| **EPIC 1**<br>SEGMENTATION | **→** | **EPIC 2**<br>VALIDATION & SCORING | **→** | **EPIC 3**<br>INSIGHT API | **→** | **EPIC 4**<br>DASHBOARD & RECONCILIATION | **→** | **EPIC 5**<br>DOCUMENTATION & INTEGRATION |
|---|:---:|---|:---:|---|:---:|---|:---:|---|

Pre-validation, snapshot lineage và Data Quality là quality gate xuyên suốt năm
Epic, không phải bước có thể bỏ qua trước khi phát hành output.

# Kiến trúc Sprint 2

| Lớp | Trách nhiệm | Artifact và kiểm soát |
|---|---|---|
| Input Sprint 1 | Đọc Profile/Feature/DQ đã publish. | Cùng `source_run_id`, `as_of_date`, `data_version`. |
| Eligibility | Chặn revenue lỗi, feature trùng/thiếu, metadata sai. | Excluded/quarantine reasons, không tự sửa dữ liệu. |
| Segmentation | Áp dụng rule version, precedence và fallback. | Một segment hợp lệ, `rule_id`, flags, explanation. |
| RFM scoring | Chấm R/F/M từ feature đã kiểm định. | `sprint2-score-rfm-v1`, range 0-100. |
| Score Dataset | Kết hợp score/segment và kiểm schema. | Checksum, reproducibility checksum, lineage. |
| Consumer | Đọc artifact, kiểm lineage/checksum trước hiển thị. | API error behavior, Dashboard not-ready/corrupt. |
| Reconciliation | So sánh dataset với API/Dashboard trên cùng snapshot. | Report per-check expected/actual/differences. |

**Ranh giới kiến trúc:** API và Dashboard không tự tính lại segmentation/score.
Nếu dataset, report, lineage hoặc checksum không hợp lệ, consumer báo lỗi thay vì
trả dữ liệu cũ hoặc tự tạo dữ liệu thay thế.

# Epic 1: Customer Segmentation

**Bao phủ:** `S2-C360-01`, `S2-C360-02`, `S2-C360-03`, `S2-C360-04`, `S2-DOC-02`.

**Mục tiêu:** Mỗi customer đủ điều kiện nhận đúng một trong sáu segment có thể
giải thích, tái lập và dùng thống nhất tại dataset, API, Dashboard.

Segmentation chạy tại grain `(customer_id, as_of_date)`. Row phải có cùng
snapshot metadata, không có blocking Data Quality/pre-validation issue và không
trùng Feature Dataset grain. Customer không đủ điều kiện bị reject/quarantine;
`Potential` chỉ là fallback cho customer hợp lệ.

| Precedence | Rule | Điều kiện approved draft |
|---:|---|---|
| 1 | Churn Risk | Có booking hợp lệ, `181 <= recency_days <= 365`. |
| 2 | VIP | `rfm_sum >= 10`, `m_score >= 3`, frequency `>=5`, recency `<=180`. |
| 3 | High Value | `7 <= rfm_sum <= 9`, `m_score >=3`, recency `<=180`. |
| 4 | New Customer | Profile age 0-30 ngày, `booking_count=0`, `avg_spending IS NULL`. |
| 5 | Inactive | Có booking hợp lệ, recency `>365`. |
| 6 | Potential | Fallback khi customer hợp lệ không khớp rule chuyên biệt. |

`booking_count=0` không tự suy ra New Customer vì Booking Count Scope và Paid
Transaction Scope độc lập. Rule New Customer cần lifecycle signal và không có paid
transaction hợp lệ. Customer khớp Churn Risk và tín hiệu VIP nhận primary `Churn
Risk`, đồng thời giữ `secondary_flags=["VIP"]`; flag không tạo segment thứ hai.

Tám scenario xác nhận sáu segment, boundary recency 181/365/366, precedence
Churn Risk/VIP và fallback phân biệt `booking_count=0` với New Customer. Mọi
scenario đạt expected output, có rule ID và explanation truy vết được.

**Kết quả bàn giao:** Segmentation Framework, Rule Definition,
`s2-segmentation-draft-v1`, implementation `segment_customer()` và scenario log.

# Epic 2: Data Validation, Scoring và Customer Score Dataset

**Bao phủ:** `S2-DATA-01`, `S2-DATA-02`, `S2-DATA-03`, `S2-DATA-04`, `S2-DOC-03`.

**Mục tiêu:** Chỉ phát hành score/segment trên input hợp lệ; score phải có công
thức, version và khả năng tái lập.

Pre-validation phát hiện revenue âm/không parse được, feature bắt buộc thiếu,
metadata sai và row Feature Dataset trùng. Không tự sửa hay bỏ qua lỗi. Revenue
lỗi hoặc row sai grain đi quarantine; `days_since_last_booking=null` lại là trạng
thái hợp lệ của customer không có booking và được chấm `r_score=1`.

| Thành phần | Input | Mapping score |
|---|---|---|
| Recency | `days_since_last_booking` | `<=30:5`, `31-90:4`, `91-180:3`, `181-365:2`, `>365` hoặc null: `1`. |
| Frequency | `booking_count` | `>=6:5`, `4-5:4`, `2-3:3`, `1:2`, `0:1`. |
| Monetary | `total_revenue` USD | `>500:5`, `(200,500]:4`, `(50,200]:3`, `(0,50]:2`, `0:1`. |

RFM-only dùng trọng số bằng nhau và `ROUND_HALF_UP`:

```text
raw = r_score + f_score + m_score
customer_score = ROUND_HALF_UP((raw - 3) / (15 - 3) * 100)
```

Ví dụ `R=5`, `F=4`, `M=4`: `raw=13`, nên
`ROUND_HALF_UP((13-3)/12*100)=83`. `engagement_score=null`,
`score_basis="RFM_ONLY"`, `active_components=["R","F","M"]`; Sprint 1 chưa
có behavioral input độc lập nên không tạo Engagement proxy làm double-count R/F.

Customer Score Dataset kết hợp output segmentation và scoring cùng snapshot. Nó
ghi `formula_version=sprint2-score-rfm-v1`, rule version, checksum, reproducibility
checksum và partition reconciliation. Acceptance run có checksum
`99594ca535529e31ad7b9d2ea02ad4d70dadc52119195a9f9925f36539b45eb0` và
reproducibility checksum
`d30f52f25491f65551d2c16dbd0841379caa0401fe492ff2002e8a838f7dbbab`.

**Kết quả bàn giao:** pre-validation output, RFM-only scoring pipeline, Customer
Score Dataset và Validation Report `PASS` với 100 input/100 valid/0 rejected/0
quarantined trên acceptance fixture.

# Epic 3: Customer Insight API

**Bao phủ:** `S2-ANL-01`, `S2-ANL-02`.

**Mục tiêu:** Cung cấp API read-only để consumer tra cứu profile, segment, score
và catalog segment từ artifact đã publish.

API dùng hai run ID: `SOURCE_RUN_ID` cho Customer Profile/Feature và
`SCORE_DATASET_RUN_ID` cho Score Dataset. Khi load score dataset, service từ chối
lineage không khớp source run, report không `COMPLETE`, sai run ID hoặc sai dataset
path. Vì vậy API không trả segment/score của một snapshot khác profile đang cấu hình.

| HTTP | Code | Hành vi |
|---:|---|---|
| 200 | - | Request hợp lệ, trả artifact-backed response. |
| 400 | `INVALID_CUSTOMER_ID` | ID không phải số nguyên dương. |
| 404 | `CUSTOMER_NOT_FOUND` | Customer không tồn tại; `/segment` và `/score` cũng dùng cho row quarantine. |
| 409 | `SCORE_NOT_READY` | Customer hợp lệ nhưng Score Dataset chưa sẵn sàng. |
| 500 | `INTERNAL_ERROR` | Snapshot hoặc Score Dataset corrupt/không đọc được. |

`/profile` không trả `email`, `phone`, `birthday`. Với feature không available sau
pre-validation, endpoint trả `feature_availability="UNAVAILABLE_PREVALIDATION"`
segment theo precedence và fallback đã công bố.

**Kết quả bàn giao:** API contract, implementation artifact-backed, API Usage
Guide và smoke-test flow 200/404/409. Sprint 2 chưa dùng `/v1`, authentication,

# Epic 4: Dashboard, Analytics và Reconciliation

**Bao phủ:** `S2-ANL-03`, `S2-ANL-04`.

**Mục tiêu:** Hiển thị insight đúng trên Customer Score Dataset và chứng minh
Dashboard/API/dataset nhất quán bằng kiểm tra tự động.

Dashboard chỉ đọc artifact đã publish. Nó kiểm report `COMPLETE`, source lineage,
artifact corrupt hoặc stale, Dashboard không hiển thị dữ liệu cũ là dữ liệu hợp lệ.

| Khu vực | Nội dung và kiểm soát |
|---|---|
| Segment Distribution | Count/tỷ lệ đủ sáu segment; segment count 0 vẫn hiển thị. |
| Revenue Distribution | Join `total_revenue` Sprint 1 theo `customer_id`; không đổi revenue thiếu thành 0. |
| VIP List | Chỉ VIP, sort score giảm dần rồi customer ID tăng dần; không có PII; phân trang UI. |

Nút `Làm mới dữ liệu` đọc lại `SCORE_DATASET_RUN_ID` và artifact; cả ba khu vực
được dựng trên một snapshot. Acceptance dashboard có tổng 100 customer, revenue
`6000.00`, và 5 VIP thứ tự `2, 4, 1, 3, 5`.

Reconciliation dùng Customer Score Dataset là nguồn sự thật, API thực qua
TestClient và cùng aggregation với Dashboard. Sáu check đều `PASS`:

1. `segment_distribution_vs_dataset`
2. `revenue_distribution_vs_source`
3. `vip_list_vs_dataset`
4. `api_vs_dataset`
5. `segments_catalog_vs_contract`
6. `metadata_consistency`

Revenue đối soát bằng `Decimal` không có tolerance ẩn; tỷ lệ có tolerance `1e-9`.
`api_vs_dataset` yêu cầu customer đại diện đủ sáu segment và so sánh profile,
feature availability, segment, score, metadata, PII policy. Mỗi sai lệch được ghi
`expected`, `actual`, `field` và `customer_id` khi có thể.

# Epic 5: Documentation, Integration và Handoff

**Bao phủ:** `S2-INT-01`, `S2-DOC-01`.

**Mục tiêu:** Để Marketing/CRM/downstream consumer có thể tra cứu, làm mới và tái
lập luồng mà không cần sửa source hoặc hiểu implementation nội bộ.

API Usage mô tả response envelope, metadata, bốn endpoint, `400/404/409/500`, PII
policy và cách phân biệt customer không tồn tại với score chưa sẵn sàng. Dashboard
Guide hướng dẫn đọc metadata sidebar, refresh, ba khu vực phân tích và trạng thái
`not ready`/`corrupt`.

Acceptance integration run dùng Team A-compatible HTTP mock qua `TeamAClient`:

| Artifact | Run ID |
|---|---|
| Source | `20260810T074930Z-169b182f` |
| Pre-validation | `20260810T074930Z-8eaa0c6c` |
| Score Dataset | `20260810T074931Z-51d686b8` |
| Validation Report | `20260810T075058Z-09e30305` |

Render demo build một fixture deterministic, loại email/phone/birthday, đổi tên
thành `Demo Customer NNN` và tính lại checksum. API `GET /health` và Dashboard
`GET /_stcore/health` đều trả `200` tại thời điểm evidence.

Designated downstream HTTP consumer đã gọi thật `GET /customer/1/profile`,
`/segment`, `/score` và `GET /segments` trên Render, tất cả trả `200`. Evidence
lưu timestamp và response đã khử nhạy cảm. Đây không phải xác nhận Team C đã tích
hợp production.

### Demo triển khai

Customer Insight API và Customer Intelligence Dashboard đã được deploy dưới dạng
synthetic demo. API cung cấp health check và bốn endpoint Insight; Dashboard hiển
thị Segment Distribution, Revenue by Segment và VIP List trên cùng snapshot.

| Demo | URL |
|---|---|
| Customer Insight API | `https://customer-intelligence-api-demo.onrender.com` |
| Swagger UI | `https://customer-intelligence-api-demo.onrender.com/docs` |
| Customer Intelligence Dashboard | `https://customer-intelligence-dashboard-demo.onrender.com` |

![Customer Intelligence Dashboard: KPI, phân bố segment, doanh thu và VIP List.](sprint2/evidence/dashboard.png){width=6.35in}

*Hình 1. Customer Intelligence Dashboard với snapshot, KPI, hai biểu đồ phân tích và VIP List.*

![Customer 1 Profile API response: profile, features và metadata snapshot.](sprint2/evidence/customer_1_profile.png){width=6.35in}

*Hình 2. API response `GET /customer/1/profile` với HTTP 200, profile synthetic, feature và metadata.*

![Customer Insight API Swagger UI với health check và bốn endpoint Insight.](sprint2/evidence/insight_api.png){width=6.35in}

*Hình 3. Swagger UI của Customer Insight API với health check và bốn endpoint Insight.*

# Quality Gate: Validation và kiểm thử đầu-cuối

| **SPRINT 1**<br>ARTIFACT | **→** | **PRE-**<br>VALIDATION | **→** | **SCORE +**<br>SEGMENT | **→** | **DATASET +**<br>RECONCILIATION | **→** | **API +**<br>DASHBOARD |
|---|:---:|---|:---:|---|:---:|---|:---:|---|

| Kiểm tra | Kết quả | Ý nghĩa |
|---|---|---|
| Task bắt buộc Sprint 2 | 16/16 DONE | Tất cả P0/P1 deliverable hoàn thành. |
| Scenario segmentation | 8/8 PASS | Sáu segment, precedence và fallback có explanation. |
| Acceptance fixture | 100/100 valid | 0 rejected, 0 quarantined. |
| Reconciliation | 6/6 PASS | Dataset, API, Dashboard, revenue và metadata khớp. |
| Test suite | 512 passed | Unit, contract, integration, deployment artifact và negative path. |
| Health demo | API/Dashboard 200 | Render synthetic services truy cập được tại evidence time. |

Kiểm chứng là nội bộ và chạy trên synthetic fixture. Nó chứng minh implementation
và consistency của Team B, không chứng minh availability, latency, production
distribution hoặc behavior runtime của Team A/Team C.

# Bonus Experiments

## 1. K-Means so với rule-based segmentation

`S2-ANL-05` là thử nghiệm exploratory, không thay sáu segment chính thức. K-Means
dùng `has_booking`, log recency, log frequency và log revenue; không dùng customer
ID, PII, segment, score hay R/F/M để tránh leakage. Dữ liệu được log-transform,

Trên fixture 100 customer, `K=6` có silhouette `0.993`, không có cluster nhỏ và
gần như ánh xạ 1:1 với sáu segment. `K=7` đạt silhouette 1.0 nhưng tách vụn cluster
2/3 customer nên không được khuyến nghị. Kết luận: giữ rule-based làm output chính
vì có threshold, precedence và explanation; K-Means chỉ hỗ trợ khám phá pattern và
calibrate threshold trên data thật.

## 2. Customer Persona

`S2-C360-05` là persona catalog documentation-only, không thay primary segment.
Luxury Traveler có thể đánh giá thử bằng `segment IN {VIP, High Value}` và
`avg_spending IS NOT NULL`. Family Traveler thiếu `party_size`, `child_count` hoặc
`family_room_signal`; Business Traveler thiếu `trip_purpose`,
`corporate_account_id` hoặc `company_booking_signal`, nên chưa được suy diễn bằng
proxy. Persona có thể overlap; primary segment vẫn chỉ có một theo precedence.

## 3. Simple CLV

`S2-ANL-06` tách `historical_value`, `projected_future_value` và
`clv_simple_total` trong horizon 12 tháng. Projection dùng booking rate lịch sử và
activity multiplier theo recency: `<=90:1.00`, `91-180:0.50`, `181-365:0.20`,
`>365:0.00`. Trên fixture: 100 eligible, 65 có projection, 35 no-projection;
historical total `6000.00`, projected total `41774.50`, CLV total `47774.50`.

Đây là revenue proxy, không có margin/cost, retention model hoặc backtest; không
được dùng làm production CLV/forecast.

## 4. JSON Rule Engine

`S2-C360-06` chứng minh precedence, fallback và threshold thay đổi từ JSON config
mà không sửa source. Prototype chỉ hỗ trợ `eq`, `gt`, `gte`, `lte`, `is_null`,
validate malformed JSON, duplicate key, schema, operator, missing fact và template
trước evaluation. Thay VIP threshold từ 10 sang 11 trên JSON hợp lệ đổi result từ
VIP sang Potential với cùng facts. Đây là JSON-only experiment, không thay logic
Sprint 2, không có YAML/reload/rollback hay runtime integration; generic Rule
Processor là scope Sprint 3.

# Quyết định kỹ thuật và nghiệp vụ

| Quyết định | Lý do |
|---|---|
| Rule-based là segmentation chính | Có ngưỡng, precedence và explanation phục vụ audit/marketing. |
| Churn Risk trước VIP | Cảnh báo rời bỏ cần ưu tiên; tín hiệu VIP giữ bằng flag phụ. |
| `Potential` không chứa data lỗi | Giữ phân biệt nhu cầu business với reject/quarantine. |
| RFM-only, Engagement deferred | Chưa có behavioral input độc lập; tránh proxy/double-count. |
| Monetary USD-only | Không tự thêm currency conversion khi chưa có policy. |
| Dataset là source of truth | API/Dashboard không tính lại và phải kiểm lineage/checksum. |
| Public demo chỉ synthetic | API chưa auth/rate limit; không công bố PII/data thật. |

# Giới hạn và Sprint 3

| Giới hạn | Tác động | Bước tiếp theo |
|---|---|---|
| Rule/score là approved draft | Threshold chưa đủ cơ sở production. | Sensitivity analysis trên data Team A thật. |
| Lifecycle/timezone Team A chưa xác nhận | New Customer có thể sai semantic. | Chốt `created_at`, timezone và history contract. |
| API chưa authentication/rate limit | Không được public data thật. | Bổ sung authz, rate limit, audit/observability. |
| Render free tier | Không có SLA, có cold start. | Production hosting và monitoring. |
| Engagement chưa có input canonical | Score chưa phản ánh engagement ngoài RFM. | Scope-change, feature definition và formula version mới. |
| Persona Family/Business thiếu feature | Chưa thể runtime assignment. | Bổ sung feature/DQ policy trực tiếp từ Team A. |
| K-Means/CLV experimental | Không đại diện production prediction. | Calibrate/backtest trên data thật trước quyết định vận hành. |
| Rule Engine prototype | Chưa có config lifecycle vận hành. | Generic YAML/JSON processor, approval, reload/rollback. |
| Team C chưa production integration | Chưa chứng minh consumer thật sử dụng API. | Smoke test và evidence trên môi trường tích hợp. |

# Phụ lục: coverage và tài liệu tra cứu

## 1. Bảng coverage Sprint 2

| Epic | Task | Deliverable | Trạng thái |
|---|---|---|---|
| Segmentation | `S2-C360-01` | Framework, precedence, fallback | DONE |
| Segmentation | `S2-C360-02` | Sáu rule và threshold draft | DONE |
| Segmentation | `S2-C360-03` | Rule-based implementation + tests | DONE |
| Segmentation | `S2-C360-04` | 8 scenario business | DONE |
| Segmentation | `S2-DOC-02` | Rule Definition reviewed | DONE |
| Validation & Scoring | `S2-DATA-01` | Pre-validation/eligible list | DONE |
| Validation & Scoring | `S2-DATA-02` | RFM-only scoring pipeline | DONE |
| Validation & Scoring | `S2-DATA-03` | Customer Score Dataset | DONE |
| Validation & Scoring | `S2-DATA-04` | Sprint 2 Validation Report | DONE |
| Validation & Scoring | `S2-DOC-03` | Score Formula RFM-only | DONE |
| Insight API | `S2-ANL-01` | API specification | DONE |
| Insight API | `S2-ANL-02` | Customer Insight API | DONE |
| Dashboard & Analytics | `S2-ANL-03` | Dashboard ba khu vực | DONE |
| Dashboard & Analytics | `S2-ANL-04` | KPI/API/Dataset reconciliation | DONE |
| Documentation & Integration | `S2-DOC-01` | API Usage và Dashboard Guide | DONE |
| Documentation & Integration | `S2-INT-01` | End-to-end integration evidence | DONE |
| Bonus | `S2-ANL-05` | K-Means comparison | DONE |
| Bonus | `S2-C360-05` | Customer Persona catalog | DONE |
| Bonus | `S2-ANL-06` | Simple CLV experiment | DONE |
| Bonus | `S2-C360-06` | JSON Rule Engine experiment | DONE |

## 2. Evidence chính

| Nội dung | Tài liệu |
|---|---|
| Scope, DoD và task status | `BACKLOG/SPRINT_2_SEGMENTATION_INSIGHT.md` |
| Segmentation và Rule Definition | `docs/sprint2/*/segmentation_framework.md`, `segmentation_rule_definition.md` |
| Scenario và integration evidence | `docs/sprint2/*/segmentation_scenario_validation.md`, `sprint2_integration_evidence.md` |
| Score, API, Dashboard và reconciliation | `docs/sprint2/*/score_formula.md`, `customer_insight_api_implementation.md`, `dashboard_implementation.md`, `reconciliation_implementation.md` |
| Deployment screenshots | `docs/sprint2/evidence/dashboard.png`, `customer_1_profile.png`, `insight_api.png` |
| Bonus | `kmeans_experiment.md`, `customer_persona_experiment.md`, `clv_experiment.md`, `rule_engine_experiment.md` |

## 3. Lệnh verification

```powershell
pytest tests/unit/test_segmentation.py tests/contract/test_sprint2_segmentation_scenarios.py -q
pytest tests/integration/test_sprint2_reconciliation.py -q
pytest tests/deployment/test_render_demo_artifacts.py -q
pytest -q
git diff --check
```

Sprint 2 hoàn thành luồng Customer Insight có thể giải thích và tái lập trên
synthetic acceptance fixture. Production release vẫn cần dữ liệu thật, security,
operational controls và evidence từ consumer tích hợp thực tế.
