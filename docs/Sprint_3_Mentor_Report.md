**Recommendation & Customer Intelligence API v1.0**

Mentor Report | Team B - Customer Intelligence Platform

| **MỤC TIÊU** | **KẾT QUẢ** |
|---|---|
| Hoàn thiện Customer Intelligence Platform bằng recommendation rule-based có thể giải thích, API v1 có version, Dashboard có provenance và contract bàn giao cho Team C. | Recommendation Dataset, Rule Processor YAML/JSON, Customer Intelligence API v1, Dashboard có Recommendation, API key inbound và tài liệu/contract tích hợp. |
| **KIỂM CHỨNG NỘI BỘ**<br>102 test Sprint 3 trọng tâm PASS<br>1,612 test toàn repository PASS<br>581 recommendation đã publish trên deployed snapshot<br>Dashboard Recommendation ở trạng thái `READY` | **GIỚI HẠN**<br>Rule-based v1 chưa phải mô hình học từ phản hồi thực tế.<br>Acceptance Team C dựa trên xác nhận contract bằng văn bản; không có ảnh AI Concierge trong evidence. |

# Tổng quan Recommendation & Customer Intelligence API

## 1. Bối cảnh bài toán hotel/travel

Sprint 1 tạo Customer Profile, Customer Feature Dataset và Data Quality Report.
Sprint 2 biến feature thành RFM score, segment và insight có thể đối soát. Sprint
3 trả lời câu hỏi nghiệp vụ tiếp theo: **khách hàng này nên nhận gợi ý gì, vì sao,
và consumer có thể dùng kết quả đó mà không tự tính lại logic hay không?**

Platform không phải booking engine, hệ thống gửi ưu đãi hay mô hình AI tự học. Nó
là lớp quyết định có kiểm soát giữa dữ liệu Customer 360 và các consumer như
Marketing, CRM, Dashboard hoặc AI Concierge:

- **Win-back:** ưu tiên khách Churn Risk bằng offer quay lại.
- **Retention và upsell:** dùng segment đã publish cho VIP, High Value và Inactive.
- **Nurture:** dùng Discovery Offer cho Potential khi không có persona chuyên biệt.
- **Safety:** không suy diễn New Customer, Family, Business Traveler hoặc Golf
  Lover khi feature definition chưa được phê duyệt.

Mỗi recommendation phải mang `rule_id`, `rule_version`, evidence, explanation,
`as_of_date` và `data_version`. Một offer thiếu các thông tin này không được coi
là output Sprint 3 hợp lệ.

## 2. Customer Intelligence Platform làm nhiệm vụ gì?

Team B dùng artifact đã publish từ Sprint 1 và Sprint 2, không gọi trực tiếp
database Team A khi phục vụ API hoặc Dashboard. Rule Processor đọc một ruleset
đã validate, phát hành Recommendation Dataset, rồi API/Dashboard chỉ đọc
artifact đó.

| Lớp | Trách nhiệm | Output hoặc kiểm soát chính |
|---|---|---|
| Customer 360 Sprint 1 | Cung cấp Profile, Feature Dataset, DQ và source metadata. | `source_run_id`, feature đã publish. |
| Customer Score Sprint 2 | Cung cấp RFM score, segment, explanation và score lineage. | Customer Score Dataset. |
| Rule Loader + Validator | Đọc YAML/JSON, kiểm schema, persona partition, template, operator và fallback. | Chỉ active ruleset hợp lệ. |
| Rule Processor | Chọn một rule theo `priority DESC`, rồi `rule_id ASC`. | Recommendation, evidence, explanation, rank `1`. |
| Recommendation Pipeline | Đối soát input/output, checksum, rule coverage và quarantine. | Recommendation Dataset + Validation Report. |
| API v1 + Dashboard | Đọc artifact cùng lineage; từ chối snapshot corrupt. | API response, Dashboard provenance. |
| Team C / consumer | Hiển thị summary hoặc recommendation theo contract. | Contract v1.0, timeout/retry/error policy. |

## 3. Luồng dữ liệu giữa các team

```text
User / Web / App
  -> Team A APIs
  -> Team B Sprint 1: Customer Profile + Feature Dataset + DQ Report
  -> Team B Sprint 2: Customer Score Dataset + Segment + RFM
  -> Team B Sprint 3: Rule Loader -> Rule Processor -> Recommendation Dataset
  -> Customer Intelligence API v1 + Dashboard
  -> Team C AI Concierge / Marketing / CRM
```

![Luồng artifact qua ba sprint.](presentation/assets/sprint-architecture.svg){width=6.35in}

*Hình 1. Mỗi sprint phát hành artifact mới từ artifact sprint trước. Consumer chỉ
đọc artifact đã publish và không tự tính lại logic nghiệp vụ của tầng trước.*

Ba metadata bảo vệ việc không trộn snapshot là `source_run_id`, `as_of_date` và
`data_version`. Sprint 3 bổ sung `rule_version` và `ruleset_checksum`: cùng version
nhưng checksum khác nghĩa là hai ruleset khác nhau, nên consumer phải truy vết đúng
artifact đã tạo output thay vì đọc file YAML hiện tại.

### Hệ thống đã tạo gì và đang phục vụ thế nào?

Một lần chạy hoàn chỉnh tạo các đầu ra theo thứ tự dưới đây. Chỉ các artifact đã
được publish mới là đầu vào cho API và Dashboard; thư mục `data/` của máy chạy
pipeline không phải nguồn phục vụ runtime.

```text
Team A APIs
  -> Sprint 1: source snapshot, Customer Profile, Feature Dataset, DQ/manifest
  -> Sprint 2: Customer Score Dataset, validation/reconciliation report
  -> Sprint 3: Recommendation Dataset, validation report và ruleset provenance
  -> S3 published/current.json (pointer tới đúng bộ artifact đã kiểm checksum)
  -> API v1 và Dashboard chỉ-đọc
  -> Team C / consumer
```

| Lớp đầu ra | Vai trò đối với lớp sau | Định danh cần đối chiếu |
|---|---|---|
| Sprint 1 source snapshot | Nguồn Profile/Feature của Customer 360. | `source_run_id`, `as_of_date`, `data_version` |
| Sprint 2 Customer Score Dataset | Nguồn RFM, score, segment và explanation. | `score_dataset_run_id`, source lineage |
| Sprint 3 Recommendation Dataset | Nguồn offer, `rule_id`, evidence và explanation. | `recommendation_dataset_run_id`, `rule_version`, ruleset checksum |
| Published pointer | Chỉ định một bộ artifact cùng lineage để runtime tải và kiểm digest. | `published/current.json` và digest từng artifact |

**Deployment hiện hành.** Merge vào `main` kích hoạt GitHub Actions; workflow dùng
GitHub OIDC nhận deploy role, gửi lệnh qua AWS Systems Manager đến EC2. Script trên
EC2 pull image immutable rồi Docker Compose recreate ba container: API, Dashboard và
Caddy. Caddy là reverse proxy công khai; API và Dashboard chỉ đọc cache đã xác minh từ
S3 pointer. Chi tiết vận hành, quyền IAM và rollback nằm ở
`docs/ops/cicd-operations-runbook.md`; phần này là tóm tắt cho người đọc report.

Receipt hosted mới nhất đã commit tại
`docs/ops/evidence/hosted-smoke-20260826T051104Z/hosted_serving_smoke.json`: ngày
`2026-08-26`, `data_version=sprint1`, `rule_version=1.0`; `/api/health` và ba route
v1 trả `200` qua HTTPS công khai. Receipt này chứng minh deployment/proxy/runtime tại
thời điểm chạy, **không** chứng minh Team C đã gọi API.

## 4. Demo các output của Sprint 3

### 4.1. Recommendation Dataset và validation

Deployed snapshot có `source_run_id=20260826T093057Z-c0507d75`, Score Dataset
`20260826T093203Z-2bcfc9b0` và Recommendation Dataset
`20260826T093203Z-9c85eb44`. Artifact hoàn thành ngày dữ liệu `2026-08-26`,
`data_version=sprint1`, `rule_version=1.0`.

```json
{
  "status": "COMPLETE",
  "published_recommendation_count": 581,
  "matched_rule_count": 467,
  "fallback_count": 114,
  "matched_rule_pct": 80.4,
  "fallback_pct": 19.6,
  "rule_version": "1.0"
}
```

Snapshot đang phục vụ có `581` recommendation đã publish: `467` customer khớp
production rule và `114` New Customer dùng `SYSTEM_FALLBACK`. Dashboard chỉ
đọc result report của run đã publish, không đọc `rule.yaml` hiện tại; trạng thái
Recommendation là `READY`. Phân bố này mô tả **snapshot deploy cụ thể**, không
phải tỷ lệ được dùng để đánh giá chất lượng chung của rule:

| Rule | Persona / outcome | Số customer | Tỷ lệ |
|---|---|---:|---:|
| `REC-POTENTIAL-001` | Potential -> Discovery Offer | 215 | 37.01% |
| `SYSTEM_FALLBACK` | New Customer chưa có rule production | 114 | 19.62% |
| `REC-CHURN-001` | Churn Risk -> Win-back Offer | 92 | 15.83% |
| `REC-INACTIVE-001` | Inactive -> Reactivation Offer | 83 | 14.29% |
| `REC-VIP-001` | VIP -> Luxury Resort Package | 66 | 11.36% |
| `REC-HIGH-VALUE-001` | High Value -> Premium Stay Upgrade | 11 | 1.89% |

### 4.2. Rule match và fallback

Năm production rule được xét theo thứ tự ưu tiên giảm dần rồi `rule_id` tăng dần.
Mỗi customer nhận tối đa một recommendation có `rank=1`.

| Priority | Rule ID | Persona | Recommendation code | Recommendation title |
|---:|---|---|---|---|
| 600 | `REC-CHURN-001` | Churn Risk | `WIN_BACK_OFFER` | Win-back Offer |
| 500 | `REC-VIP-001` | VIP | `LUXURY_PACKAGE` | Luxury Resort Package |
| 400 | `REC-HIGH-VALUE-001` | High Value | `PREMIUM_UPGRADE` | Premium Stay Upgrade |
| 200 | `REC-INACTIVE-001` | Inactive | `REACTIVATION_OFFER` | Reactivation Offer |
| 100 | `REC-POTENTIAL-001` | Potential | `DISCOVERY_OFFER` | Discovery Offer |

`SYSTEM_FALLBACK` là contract hoàn chỉnh, không phải exception bị che giấu. Khi
không rule nào đủ điều kiện khớp, output vẫn có `rule_id=SYSTEM_FALLBACK`,
`rule_version` active, `recommendation_code=GENERAL_OFFER`,
`evidence.outcome=NO_ELIGIBLE_RULE_MATCHED` và explanation đã render.

`New Customer`, `Family`, `Business Traveler` và `Golf Lover` thuộc
`excluded_personas`. Với snapshot live, ba New Customer nhận fallback vì thiếu
`customer_lifecycle_and_timezone_semantics`; hệ thống không biến `booking_count=0`

### 4.3. Customer Intelligence API v1

API công bố ba route versioned. Mọi data route runtime yêu cầu header
`X-API-Key`; server dùng `CUSTOMER_INTELLIGENCE_API_KEY`. Header key không xuất
hiện trong report, log evidence hoặc ảnh minh họa.

| Endpoint | Nội dung |
|---|---|
| `GET /v1/customer/{id}/summary` | Profile rút gọn, segment, RFM, feature cần thiết và recommendation chính. |
| `GET /v1/customer/{id}/insight` | Profile, feature, segment, score, explanation và version metadata. |
| `GET /v1/customer/{id}/recommendation` | Recommendation rank `1`, code/title, rule, evidence và explanation. |

Response dùng envelope `{data, meta, error}`. `meta` có `as_of_date`,
`data_version`, `rule_version` và `request_id`; consumer đọc version từ response,
không hard-code. API không trả email, phone hoặc ngày sinh đầy đủ.

| HTTP | Code | Hành vi |
|---:|---|---|
| 200 | - | Trả response từ snapshot artifact hợp lệ. |
| 400 | `INVALID_CUSTOMER_ID` | ID không phải số nguyên dương. |
| 401 | `API_KEY_INVALID` | Thiếu hoặc sai `X-API-Key`. |
| 404 | `CUSTOMER_NOT_FOUND` | Customer không có trong snapshot. |
| 409 | `DATA_NOT_READY` | Artifact/source/score/ruleset chưa sẵn sàng. |
| 500 | `INTERNAL_ERROR` | Lỗi service hoặc artifact không thể phục vụ. |
| 503 | `API_AUTH_NOT_CONFIGURED` | Runtime không cấu hình inbound API key. |

Deployed API đã trả HTTP `200` cho customer `1`: `DISCOVERY_OFFER`,
`REC-POTENTIAL-001`, outcome `MATCHED`, segment `Potential`. API key trong
request đã được che.

![Response từ deployed API, API key đã che.](presentation/assets/live-api-recommendation.svg){width=6.35in}

*Hình 2. Evidence HTTP 200 từ deployed API. Customer ID, rule và metadata được giữ
để truy vết; credential không được lưu.*

### 4.4. Dashboard có provenance và explanation

Dashboard là read-only view. Nó không tính lại segment, score, rule, evidence
hay explanation. Score Dataset là dependency bắt buộc; Recommendation Dataset có
thể suy giảm cục bộ để các màn Sprint 2 vẫn hoạt động nếu gợi ý chưa sẵn sàng hoặc
corrupt.

| Màn hình | Nội dung | Nguồn |
|---|---|---|
| Tổng quan | KPI, phân bố segment, doanh thu, top customer và VIP list. | Score Dataset + Feature Dataset. |
| Kết quả gợi ý | Ruleset provenance, distribution theo offer/rule và run counters. | Recommendation Dataset + result report. |
| Chi tiết khách hàng | Feature, RFM, segment, recommendation, explanation và rule evidence. | Sprint 1/2/3 artifact cùng snapshot. |

Sidebar **Nguồn dữ liệu** cho biết score run ID, source run ID, recommendation
run ID, `data_version`, `rule_version` và refresh time. Trước khi hiển thị
recommendation, Dashboard dùng cùng gate với API v1: kiểm report `COMPLETE`,
checksum, source/score lineage, metadata, rule version và membership giữa score
row với recommendation row.

Evidence Dashboard trong report không đưa ảnh chi tiết customer vào DOCX để tránh
phát hành tên hiển thị từ production snapshot. Report dùng result report, validation
report và metadata sidebar để đối chiếu. Với một customer, Dashboard hiển thị
recommendation match theo `evidence.matched_conditions`; với fallback, nó hiển thị
`SYSTEM_FALLBACK`, fallback reason và missing feature đã publish. Cả hai đều là
artifact-backed output, không phải logic UI tự suy diễn.

### 4.5. Team C contract và handoff

Contract v1.0 quy định Team C AI Concierge dùng `summary` và `recommendation`
trong đợt đầu. Client timeout đề xuất là 5 giây; chỉ retry lỗi kết nối hoặc
`502/503/504`, tối đa hai lần. Client không retry `400`, `401`, `404`, `409`,
`500` hoặc `503 API_AUTH_NOT_CONFIGURED`.

**Output giao cho Team C là API response, không phải raw data hoặc quyền đọc S3.**
Team C đọc một customer qua API v1 và luôn dùng `meta` trong response để biết
snapshot/version đang phục vụ. Key inbound được cấp qua kênh bí mật tách riêng; không
ghi key vào guide, ticket, receipt, ảnh hoặc source code.

| Hạng mục handoff | Nội dung Team C nhận/dùng | Kiểm tra hoặc hành động |
|---|---|---|
| Base URL | `https://customer-intelligence.duckdns.org` | Health API là `GET /api/health`; không dùng `/health` vì route đó thuộc Dashboard. |
| Endpoint bắt buộc đợt đầu | `GET /v1/customer/{id}/summary` và `GET /v1/customer/{id}/recommendation` | `insight` là route bổ sung khi consumer cần feature/score/explanation đầy đủ. |
| Xác thực | Header `X-API-Key` với credential inbound Team B cấp qua kênh riêng | Không đưa key vào log, screenshot hay evidence. |
| Phiên bản/snapshot | `meta.as_of_date`, `meta.data_version`, `meta.rule_version`, `meta.request_id` | Consumer hiển thị/ghi lại metadata response, không hard-code version hoặc run ID. |
| Lỗi cần xử lý | `400`, `401`, `404`, `409`, `500`, `503` theo contract | Chỉ retry lỗi kết nối hoặc `502/503/504`, tối đa hai lần; không retry mù lỗi dữ liệu/auth. |

| Câu hỏi chứng minh | Bằng chứng hiện có | Điều chưa được chứng minh |
|---|---|---|
| Team C đã hiểu contract và có thể bắt đầu tích hợp? | Có: Team C review/xác nhận bằng văn bản ngày `2026-08-21`; contract, mock và guide đã bàn giao. | Không thay thế một request phát từ môi trường Team C. |
| Deployment của Team B có phục vụ API v1? | Có: hosted serving smoke ghi `/api/health` và ba route v1 trả `200` qua HTTPS công khai. | Caller là API container của Team B, không phải Team C. |
| Team C đã nhận hoặc gọi output runtime? | Chưa có evidence trong workspace. | Cần receipt do Team C tự tạo từ môi trường của họ. |

**Bằng chứng Team C nhận được output.** Để hoàn tất acceptance vận hành, Team C cần
tự tạo một receipt đã khử nhạy cảm từ môi trường của họ, ghi: thời điểm UTC, endpoint,
HTTP status, `meta.request_id` và ba metadata snapshot. Request header API key, payload
PII và secret không được nộp. Team B đối chiếu receipt đó với thời điểm/runtime log;
hosted smoke của Team B không thể thay thế receipt này.

Team C xác nhận ngày `2026-08-21` đã review contract v1.0.0, client tương thích,
để đóng `S3-INT-02`. Evidence không có ảnh UI AI Concierge hoặc request/response
do Team C ghi lại, nên report không suy diễn rằng đã có production observability
hoặc SLA consumer.

## 5. Phạm vi đã kiểm chứng

| Hạng mục | Trạng thái | Bằng chứng hoặc giới hạn |
|---|---|---|
| Ruleset YAML/JSON, schema và persona partition | Đã validate | Rule review RR-01 đến RR-10, contract tests và validator tests. |
| Recommendation Pipeline và Dataset | Đã publish | Deployed snapshot có 581 recommendation, Dashboard `READY`; 467 match và 114 fallback. |
| Precedence, fallback và missing feature | Đã validate | Priority/rule ID tie-break, fallback contract, New Customer exclusion. |
| Reload, invalid config và rollback | Đã validate | Focused acceptance xác nhận only-target change, invalid candidate rejected, rollback khôi phục output. |
| API v1 và authentication | Đã validate nội bộ | Contract, routes, error envelope, inbound `X-API-Key` và deployed HTTP 200. |
| Dashboard v1 và reconciliation | Đã validate nội bộ | Published-artifact gate, customer detail, recommendation distribution và integration tests. |
| Team C integration acceptance | Đã hoàn thành theo xác nhận | Team C review bằng văn bản; không có UI evidence Team C trong workspace. |
| Mô hình học/feedback loop | Ngoài phạm vi v1 | Không có collaborative filtering, ranking model, A/B test hoặc metric online. |

# Luồng bốn Epic

| **EPIC 1**<br>STRATEGY & CONTRACT | **→** | **EPIC 2**<br>RULE ENGINE & DATASET | **→** | **EPIC 3**<br>API v1 & DASHBOARD | **→** | **EPIC 4**<br>INTEGRATION & HANDOFF |
|---|:---:|---|:---:|---|:---:|---|:---:|

Lineage, rule validation, checksum, PII boundary và kiểm thử đầu-cuối là quality
gate xuyên suốt bốn Epic.

# Kiến trúc Sprint 3

| Lớp | Trách nhiệm | Artifact và kiểm soát |
|---|---|---|
| Input Sprint 1/2 | Đọc Profile, Feature, Score và segment cùng snapshot. | `source_run_id`, score run ID, `as_of_date`, `data_version`. |
| Rule configuration | Khai báo persona, condition, offer, priority, fallback và template. | YAML/JSON canonical, schema, `rule_version`. |
| Loader + validator | Từ chối syntax/schema/persona/operator/template không hợp lệ trước activation. | Last-valid ruleset giữ active. |
| Rule Processor | Đánh giá rule tất định, trace condition, xử lý missing feature và fallback. | `rule_id`, evidence, explanation, `rank=1`. |
| Recommendation Dataset | Publish output cho từng customer hợp lệ. | Result report, checksum, reproducibility checksum. |
| Consumer gate | Kiểm lineage/checksum/report trước API/Dashboard response. | `READY`, `NOT_READY`, `CORRUPT`; không dùng stale output. |

**Ranh giới kiến trúc:** API và Dashboard không đọc database Team A và không tự
đánh giá lại rule. Nếu artifact/report/lineage/checksum không hợp lệ, API trả lỗi
đúng contract và Dashboard từ chối lớp Recommendation thay vì suy ra output khác.

# Epic 1: Recommendation Strategy và API Contract

**Bao phủ:** `S3-C360-01`, `S3-C360-02`, `S3-C360-03`, `S3-INT-01`.

**Mục tiêu:** Chuyển segment Sprint 2 thành recommendation có giải thích, nhưng
không mở rộng persona bằng proxy hoặc hard-code business rule vào source.

Rule production chỉ tham chiếu `supported_personas`: Churn Risk, VIP, High Value,
Inactive và Potential. `supported_personas` và `excluded_personas` là hai tập loại
trừ nhau; một persona chỉ được activate khi có feature definition đã phê duyệt,

| Quyết định | Lý do |
|---|---|
| Rule-based là output v1 | Có precedence, explanation và audit trail; không giả định training label hoặc feedback chưa có. |
| `priority DESC`, `rule_id ASC` | Cùng snapshot/ruleset luôn cho cùng recommendation, không phụ thuộc thứ tự file. |
| Fallback hoàn chỉnh | Customer hợp lệ không match vẫn nhận output truy vết được, không có field trống. |
| New Customer bị loại | Thiếu lifecycle/timezone semantics; không suy diễn từ booking count. |
| Không infer Family/Business/Golf | Không dùng proxy cho feature chưa được định nghĩa. |

**Kết quả bàn giao:** Recommendation Strategy v1.0, rule schema, YAML/JSON
canonical, Rule Review RR-01..RR-10 và Customer Intelligence API Contract v1.0.

# Epic 2: Rule Processor, Recommendation Pipeline và Validation

**Bao phủ:** `S3-DATA-01`, `S3-DATA-02`, `S3-DATA-03`, `S3-DATA-04`.

**Mục tiêu:** Chỉ publish recommendation từ ruleset hợp lệ và input snapshot cùng
lineage; thay rule hợp lệ không cần sửa runtime source code.

Validator từ chối malformed syntax, duplicate rule ID, operator hoặc field không
được định nghĩa, persona partition sai, production rule dùng excluded persona và
template trống. Rule Processor đánh dấu `NOT_EVALUATED_MISSING_FEATURE` khi thiếu
condition input; thiếu feature không bao giờ được coi là condition match.

| Tình huống | Hành vi bắt buộc |
|---|---|
| Rule hợp lệ match | Chọn rule ưu tiên cao nhất; ghi condition/evidence/explanation. |
| Hai rule cùng priority | Chọn `rule_id` có thứ tự từ điển nhỏ hơn. |
| Rule disabled | Không tham gia evaluation. |
| Missing condition feature | Không match, trace missing feature, tiếp tục rule sau. |
| Không có rule eligible | Publish `SYSTEM_FALLBACK` đầy đủ metadata. |
| Candidate rule invalid | Reject trước activation; giữ last-valid ruleset/output. |
| Rollback canonical rule | Khôi phục checksum và normalized output baseline. |

`S3-DATA-04` chứng minh thay recommendation của một rule trong config version `1.1`
chỉ đổi tập customer do rule đó chi phối. Candidate `1.2` lỗi fallback version bị
từ chối; rollback về canonical `1.0` khôi phục baseline. Runtime source không cần
thay đổi để kích hoạt ruleset mới.

**Kết quả bàn giao:** Rule Loader/Validator, deterministic Rule Processor,
Recommendation Pipeline, Dataset/result/validation report và evidence reload/rollback.

# Epic 3: Customer Intelligence API v1 và Dashboard

**Bao phủ:** `S3-ANL-01`, `S3-ANL-02`, `S3-ANL-03`, `S3-ANL-04`.

**Mục tiêu:** Cung cấp consumer-facing API và Dashboard có thể giải thích, dùng
cùng một Recommendation Dataset đã publish và fail closed khi snapshot không đáng tin.

API v1 kiểm source Profile/Feature, Score Dataset và Recommendation Dataset cùng
lineage. Recommendation row phải có score row tương ứng, cùng segment,
`as_of_date` và `data_version`. Bất kỳ mismatch nào là artifact corrupt, không
phải điều kiện để API tự recompute hoặc Dashboard hiển thị dữ liệu cũ.

Dashboard hiển thị Recommendation distribution, rule provenance, run counter,
Customer Detail, matched condition evidence hoặc fallback reason. Dashboard chỉ
chiếu `customer_id` và display name hẹp từ Profile; không đưa email, phone,

**Kết quả bàn giao:** OpenAPI/Swagger v1, API Usage Guide, authenticated API,
Dashboard v1, artifact gates và Sprint 3 reconciliation/integration tests.

# Epic 4: Integration, Documentation và Handoff

**Bao phủ:** `S3-INT-02`, `S3-DOC-01`, `S3-DOC-02`, `S3-DOC-03`, `S3-DOC-04`,
`S3-DOC-05`.

**Mục tiêu:** Cho Team C và consumer khác dùng API v1 mà không cần biết implementation
nội bộ hoặc có quyền đọc artifact file trực tiếp.

| Deliverable | Vai trò |
|---|---|
| Team C Integration Guide | Base URL, version, summary/recommendation, timeout, retry, error handling và PII boundary. |
| Rule Document | Schema, operator, production matrix, fallback, reload/rollback và missing feature. |
| Business Definition | Định nghĩa summary, insight, recommendation, evidence, explanation và metadata. |
| README | Cài đặt, cấu hình, chạy API/Dashboard, smoke test và troubleshooting. |
| Docker packaging | Đóng gói API, health check và secrets truyền từ môi trường, không đóng credential vào image. |
| Prism OpenAPI mock | Fixture match/churn/fallback/error để Team C kiểm contract trước runtime. |

**Kết quả bàn giao:** Handoff documentation và contract v1.0 đủ để Team C review;
acceptance `S3-INT-02` được owner chấp nhận theo phản hồi Team C ngày 2026-08-21.

# Quality Gate: Rule, Artifact và Consumer Consistency

| **SPRINT 1/2<br>ARTIFACT** | **→** | **RULESET<br>VALIDATION** | **→** | **RECOMMENDATION<br>DATASET** | **→** | **API/DASHBOARD<br>GATE** | **→** | **CONSUMER<br>CONTRACT** |
|---|:---:|---|:---:|---|:---:|---|:---:|---|:---:|

| Kiểm tra | Kết quả | Ý nghĩa |
|---|---|---|
| Sprint 3 focused suite | 102 passed | Rule review, contract, pipeline, validation report và Dashboard integration. |
| Live Recommendation artifact | 581 recommendation đã publish | 467 customer match rule; 114 New Customer dùng fallback. |
| Dashboard Recommendation | `READY` | Dashboard chỉ hiển thị output sau artifact gate. |
| Fallback | `SYSTEM_FALLBACK` cho 114 New Customer | Không suy diễn Welcome Promotion khi feature chưa được phê duyệt. |
| Ruleset provenance | Run ID + `rule_version=1.0` đã publish | Consumer đọc result report của run, không đọc YAML hiện tại. |
| API deploy | HTTP 200 | Endpoint recommendation trả artifact-backed response với API key đã che trong evidence. |
| Dashboard | Artifact-gated | Chỉ hiển thị recommendation khi report/checksum/lineage/schema đều hợp lệ. |

Các kiểm tra do Team B thực thi. Chúng chứng minh behavior của implementation,
artifact và contract theo fixture/live snapshot đã nêu; không phải benchmark hiệu
quả offer, availability SLA hay bằng chứng AI Concierge production telemetry.

# Giới hạn và bước tiếp theo

| Giới hạn | Tác động | Bước tiếp theo |
|---|---|---|
| Ruleset v1 chỉ rule-based | Chưa có học từ click, booking hoặc conversion. | Thu thập feedback có consent, baseline và metric trước khi thử ranking/ML. |
| Phân bố live nghiêng về Potential | Không thể suy ra hiệu quả tất cả rule từ một snapshot. | Chạy thêm live snapshot và đánh giá coverage theo thời gian. |
| New Customer thiếu lifecycle/timezone semantics | Chỉ nhận fallback, không Welcome Promotion production. | Chốt contract feature với Team A rồi review persona gate. |
| Family/Business/Golf thiếu feature | Không được cá nhân hóa bằng proxy. | Bổ sung feature definition, DQ policy và review business trước activation. |
| Team C evidence là xác nhận văn bản | Không có UI screenshot/trace do Team C lưu trong workspace. | Lưu request/response redacted, UI capture và request ID cho lần integration vận hành. |
| API key là shared inbound credential | Chưa thay thế authorization theo consumer/tenant. | Bổ sung secret rotation, authorization và audit phù hợp môi trường production. |

# Phụ lục: coverage và tài liệu tra cứu

## 1. Bảng coverage Sprint 3 core scope

| Epic | Task | Deliverable | Trạng thái trong báo cáo |
|---|---|---|---|
| Strategy & Contract | `S3-C360-01` | Recommendation Strategy v1.0 | Hoàn thành |
| Strategy & Contract | `S3-C360-02` | Rule schema YAML/JSON, precedence, fallback | Hoàn thành |
| Strategy & Contract | `S3-C360-03` | Rule review và contract test | Hoàn thành |
| Strategy & Contract | `S3-INT-01` | Customer Intelligence API Contract v1.0 | Hoàn thành |
| Rule Engine & Dataset | `S3-DATA-01` | Loader, validator, deterministic processor | Hoàn thành |
| Rule Engine & Dataset | `S3-DATA-02` | Recommendation Pipeline và Dataset | Hoàn thành |
| Rule Engine & Dataset | `S3-DATA-03` | Validation Report và coverage | Hoàn thành |
| Rule Engine & Dataset | `S3-DATA-04` | Config reload, rejection và rollback evidence | Hoàn thành |
| API & Dashboard | `S3-ANL-01` | API v1 specification | Hoàn thành |
| API & Dashboard | `S3-ANL-02` | API response và error handling | Hoàn thành |
| API & Dashboard | `S3-ANL-03` | Swagger và API Guide | Hoàn thành |
| API & Dashboard | `S3-ANL-04` | Dashboard Recommendation/explanation | Hoàn thành |
| Integration & Handoff | `S3-INT-02` | Team C contract acceptance | Hoàn thành theo xác nhận Team C |
| Integration & Handoff | `S3-DOC-01` đến `S3-DOC-05` | Guide, rule/business docs, README và Docker | Hoàn thành |

Demo video, release ceremony và product slide là hoạt động trình bày bổ sung; chúng
không thay đổi Recommendation Dataset, API v1, Dashboard hoặc contract core được
đánh giá trong báo cáo này.

## 2. Evidence chính

| Nội dung | Tài liệu hoặc artifact |
|---|---|
| Sprint scope và task status | `BACKLOG/SPRINT_3_RECOMMENDATION_API.md` |
| Recommendation strategy/rules | `docs/sprint3/vuong020304/recommendation_strategy_v1.md`, `recommendation_rule_document_v1.md`, `recommendation_rule_review.md` |
| Rule reload và rollback | `docs/sprint3/toan/s3_data_04_rule_reload_evidence.md` |
| API contract và Team C handoff | `docs/sprint3/vuong020304/customer_intelligence_api_contract_v1.md`, `team_c_integration_guide_v1.md`, `s3_int_02_team_c_integration_evidence.md` |
| API/Dashboard usage | `docs/sprint3/minh/customer_intelligence_api_usage_v1.md`, `customer_intelligence_dashboard_v1_usage.md` |
| Deployed snapshot result | Dashboard sidebar: `20260826T093057Z-c0507d75` -> `20260826T093203Z-2bcfc9b0` -> `20260826T093203Z-9c85eb44`; Recommendation page và API response ngày `2026-08-26` |
| Visual evidence đã khử nhạy cảm | `docs/presentation/assets/sprint-architecture.svg`, `live-api-recommendation.svg` |

## 3. Lệnh verification

```powershell
pytest tests/contract/test_sprint3_recommendation_rule_review.py `
  tests/contract/test_sprint3_team_c_integration_guide.py `
  tests/contract/test_sprint3_rule_document.py `
  tests/integration/test_sprint3_recommendations.py `
  tests/integration/test_sprint3_validation_report.py `
  tests/integration/test_sprint3_dashboard.py -q

pytest -q
git diff --check
```

Sprint 3 hoàn thành core scope Recommendation & Customer Intelligence API v1.0:
input artifact có lineage đi qua ruleset đã validate thành Recommendation Dataset,
hiệu quả trên dữ liệu thực và tăng cường vận hành, không chỉ thêm rule hoặc package
mới.

## Footer

Sprint 3 Mentor Report | 2026-08-26

## Header

TEAM B | CUSTOMER INTELLIGENCE PLATFORM
