# S3-C360-02: Recommendation Rule Schema và Precedence

| Trường | Giá trị |
|---|---|
| **Task** | `S3-C360-02` - Định nghĩa schema rule YAML/JSON và precedence |
| **Owner** | Cao Đặng Quốc Vương |
| **Priority** | P0 |
| **Trạng thái** | `REVIEW` |
| **Phiên bản tài liệu** | `1.0` |
| **Quyết định source-of-truth** | YAML là bản được chỉnh sửa và review; JSON là mirror tương đương |
| **Phụ thuộc** | `S3-C360-01`, `S2-DOC-02`, `S2-DOC-03`, Customer Profile, Customer Feature Dataset và Customer Score Dataset của Sprint 2 |
| **Downstream** | `S3-DATA-01` - Rule Loader, validator và Rule Processor |

## 1. Phạm vi

Tài liệu này định nghĩa contract cho recommendation ruleset v1: cấu trúc
YAML/JSON, tập persona, production rule, operator, precedence, missing feature,
fallback, validation và vòng đời cấu hình. Đây là tài liệu schema và contract
documentation only.

Rule Processor runtime, Rule Loader implementation, pipeline, API và việc sửa
Business Rule trong source code không thuộc phạm vi của Task `S3-C360-02`. Các
quy tắc ở đây là đầu vào để `S3-DATA-01` triển khai và kiểm thử.

## 2. Quy tắc source-of-truth

- `docs/sprint3/vuong020304/recommendation_rules_v1.yaml` là bản được chỉnh sửa,
  review và dùng làm YAML source-of-truth.
- `docs/sprint3/vuong020304/recommendation_rules_v1.json` là mirror tương đương
  của cùng contract, dùng cho consumer cần JSON.
- Khi thay đổi contract, chỉnh YAML trước, review bản YAML, sau đó cập nhật
  mirror JSON. Không tạo một biến thể Business Rule riêng trong JSON.
- Sau khi parse, YAML và JSON phải tạo ra **cùng một object**: cùng key, giá trị,
  kiểu dữ liệu, phần tử và thứ tự có ý nghĩa. Parsed objects must be identical.
- Việc lựa chọn YAML hay JSON chỉ là cách biểu diễn; không được làm thay đổi
  rule, precedence, fallback hoặc output.

Artifact hiện tại là `recommendation_rules_v1.yaml` và
`recommendation_rules_v1.json`, đều có `version: "1.0"`. Hai artifact này đang
chứa đúng năm production rule và fallback được mô tả trong tài liệu này.

## 3. Root schema

Root object bắt buộc có đúng các field sau:

| Field | Kiểu dữ liệu | Bắt buộc | Ý nghĩa và ràng buộc |
|---|---|---:|---|
| `version` | string không rỗng | Có | Phiên bản ruleset đang được xem xét hoặc active. Contract-affecting change phải tăng giá trị này. |
| `supported_personas` | array[string] | Có | Tập persona được phép dùng trong production rule. Không lặp phần tử. |
| `excluded_personas` | array[object] | Có | Tập persona chưa đủ điều kiện production; mỗi object chỉ có `persona` và `missing_feature_definition`. |
| `precedence` | array[string] | Có | Quy tắc sắp xếp production rule. v1 là `priority DESC`, sau đó `rule_id ASC`. |
| `rules` | array[object] | Có | Danh sách production rule. Mỗi `rule_id` là duy nhất trong ruleset. |
| `fallback` | object | Có | Recommendation contract tất định khi không có rule enabled nào đủ điều kiện khớp. |

Không được thêm root field ngoài contract hoặc bỏ field bắt buộc. `rules` là
danh sách rule, không phải map; vị trí output không được dùng để thay thế
`precedence`.

## 4. Phân vùng persona canonical

### 4.1. Tập được hỗ trợ

`supported_personas` của production v1 chính xác là:

```yaml
supported_personas:
  - "VIP"
  - "High Value"
  - "Churn Risk"
  - "Inactive"
  - "Potential"
```

Các persona này tương ứng với primary segment đã được Sprint 2 công bố. Một
production rule chỉ được tham chiếu persona trong tập này.

### 4.2. Tập bị loại trừ

`excluded_personas` của production v1 chính xác là bốn object sau:

| `persona` | `missing_feature_definition` |
|---|---|
| `New Customer` | `customer_lifecycle_and_timezone_semantics` |
| `Family` | `family_travel_signal` |
| `Business Traveler` | `business_travel_signal` |
| `Golf Lover` | `golf_interest_signal` |

Mỗi phần tử `excluded_personas` phải chứa **chính xác** hai field
`persona` và `missing_feature_definition`; cả hai đều là string không rỗng.
Không được đưa một persona vào cả hai tập. Hai tập phải disjoint và validation
phải từ chối cấu hình có **overlapping persona sets**.

`New Customer` tiếp tục nằm trong `excluded_personas`. Vì vậy production rule
không được tham chiếu `New Customer`, `Family`, `Business Traveler` hoặc
`Golf Lover`; không được dùng proxy chưa được phê duyệt để suy ra các persona
này.

`REC-NEW-001` và `WELCOME_PROMOTION` chỉ là conditional draft-only. Chúng vắng
mặt trong active files và không phải production output cho đến khi Team A đóng
production lifecycle/timezone gate, xác nhận semantics `created_at` canonical,
timezone `UTC+07:00` và dữ liệu vòng đời đủ để phân biệt New Customer. Khi chưa
có xác nhận đó, `REC-NEW-001` chỉ được dùng trong review hoặc fixture.

## 5. Production rule schema

Mỗi object trong `rules` phải có đúng các field production sau:

| Field | Kiểu dữ liệu | Bắt buộc | Ý nghĩa và ràng buộc |
|---|---|---:|---|
| `rule_id` | string không rỗng | Có | Định danh ổn định, duy nhất trong toàn bộ `rules`. Không có hai rule dùng cùng một ID. |
| `enabled` | boolean | Có | `true` để rule được xét; `false` để giữ rule trong config nhưng bỏ qua khi evaluate. |
| `priority` | integer | Có | Số lớn hơn được xét trước. Priority không cần duy nhất vì hòa được phá bằng `rule_id ASC`. |
| `persona` | string không rỗng | Có | Persona của rule; phải thuộc `supported_personas`, không được thuộc `excluded_personas`. |
| `conditions` | object | Có | Nhóm điều kiện của rule; v1 bắt buộc có field `all`. |
| `conditions.all` | array[object], không rỗng | Có | Các condition trong nhóm; mọi condition trong `all` phải đúng thì rule mới match. |
| `recommendation` | object | Có | Payload offer của rule, chỉ có `code` và `title`. |
| `recommendation.code` | string không rỗng | Có | Mã recommendation ổn định theo production matrix. |
| `recommendation.title` | string không rỗng | Có | Tên recommendation hiển thị theo production matrix. |
| `explanation_template` | string không rỗng | Có | Template giải thích lý do nghiệp vụ, render từ snapshot/evidence của customer; không được là chuỗi rỗng hoặc chỉ có khoảng trắng. |

Mỗi condition trong `conditions.all` có contract:

| Field | Kiểu dữ liệu | Bắt buộc | Ràng buộc v1 |
|---|---|---:|---|
| `field` | string không rỗng | Có | Chỉ được là `segment`. |
| `operator` | string không rỗng | Có | Chỉ được là `eq`. |
| `value` | string | Có | Bằng đúng persona của rule. |

`conditions` không được có nhóm khác ngoài `all`; v1 dùng AND giữa các condition.
Production v1 hiện có một condition cho mỗi rule. `explanation_template` phải
là chuỗi không rỗng, không chỉ gồm khoảng trắng, dùng placeholder đã được
contract phê duyệt và phải render được từ dữ liệu của cùng snapshot; không được
dùng placeholder để tạo ra một persona hoặc feature không có trong dữ liệu.

### 5.1. Allowlist placeholder của explanation

Các placeholder dưới đây là allowlist chính thức của `explanation_template`.
Source, kiểu dữ liệu và null policy là một phần của contract:

| Placeholder | Source | Type | Null policy |
|---|---|---|---|
| `recommendation.title` | current rule `recommendation.title` | non-empty string | never null |
| `segment` | Customer Score Dataset | approved segment string | never null for eligible output |
| `days_since_last_booking` | Customer Feature Dataset | integer days | required non-null for Churn Risk/Inactive explanation |
| `customer_score` | Customer Score Dataset | integer 0..100 | required non-null for VIP/High Value explanation |
| `recency_score` | Customer Score Dataset | integer 1..5 | required non-null for VIP explanation |
| `frequency_score` | Customer Score Dataset | integer 1..5 | required non-null for VIP explanation |
| `monetary_score` | Customer Score Dataset | integer 1..5 | required non-null for VIP explanation |
| `as_of_date` | snapshot metadata | ISO date string | never null for eligible output |

Placeholder không phải là field condition mới. Mỗi template có thể dùng một tập
con của allowlist, nhưng không có placeholder nào khác hợp lệ. Mọi placeholder
phải renderable từ cùng customer snapshot đang được đánh giá; không được lấy
evidence từ snapshot khác hoặc tự tạo giá trị để hoàn tất câu giải thích.

## 6. Operators và fields

Production v1 chỉ dùng:

| Thành phần | Giá trị được phép |
|---|---|
| Condition field | `segment` |
| Operator | `eq` |
| Condition value | Chuỗi bằng đúng `persona` của rule |

Ví dụ condition canonical:

```yaml
conditions:
  all:
    - field: "segment"
      operator: "eq"
      value: "VIP"
```

Không được dùng `gt`, `gte`, `lte`, `is_null`, `between` hoặc field chưa được
định nghĩa trong production v1. Mọi **unsupported operators** hoặc
**undefined fields** phải bị từ chối trước activation, không được âm thầm bỏ
qua condition.

Việc mở thêm operator hoặc field là thay đổi contract, không phải chỉnh nội bộ
đơn giản. Trước khi sử dụng phải có contract review, cập nhật schema, YAML,
JSON, validation, precedence/output evidence và bộ kiểm thử tương ứng. Không
được thêm field vào một ruleset active chỉ bằng cách sửa một artifact.

## 7. Production matrix v1

Active production matrix gồm đúng năm rule sau. Tất cả rule hiện tại có
`enabled: true`.

| Priority | `rule_id` | `persona` | Condition | `recommendation.code` | `recommendation.title` |
|---:|---|---|---|---|---|
| 600 | `REC-CHURN-001` | `Churn Risk` | `segment eq "Churn Risk"` | `WIN_BACK_OFFER` | `Win-back Offer` |
| 500 | `REC-VIP-001` | `VIP` | `segment eq "VIP"` | `LUXURY_PACKAGE` | `Luxury Resort Package` |
| 400 | `REC-HIGH-VALUE-001` | `High Value` | `segment eq "High Value"` | `PREMIUM_UPGRADE` | `Premium Stay Upgrade` |
| 200 | `REC-INACTIVE-001` | `Inactive` | `segment eq "Inactive"` | `REACTIVATION_OFFER` | `Reactivation Offer` |
| 100 | `REC-POTENTIAL-001` | `Potential` | `segment eq "Potential"` | `DISCOVERY_OFFER` | `Discovery Offer` |

`REC-NEW-001` không thuộc production matrix và không được thêm vào active
`rules` trước khi Team A lifecycle/timezone gate đóng. Draft đó có priority
`300`, persona `New Customer`, code `WELCOME_PROMOTION` và title `Welcome
Promotion`; các giá trị này chỉ là conditional draft-only, không phải cấu hình
active hiện tại.

## 8. Precedence và tính tất định

`precedence` của ruleset v1 chính xác là:

```yaml
precedence:
  - "priority DESC"
  - "rule_id ASC"
```

Rule Processor chỉ xét rule `enabled` trong configuration hợp lệ. Thứ tự được
tính bằng `priority DESC`; nếu hai rule có cùng priority thì dùng `rule_id ASC`.
Không dùng thứ tự ngẫu nhiên, thứ tự ghi trong file hay thứ tự trả về của
consumer để phá hòa. Rule match đầu tiên được chọn và recommendation production
được trả với `rank: 1`.

Thứ tự các phần tử trong mảng `rules` chỉ là cách trình bày artifact và không
phải precedence contract. Validator/Processor phải tự sắp xếp theo hai khóa
`priority` và `rule_id`; việc đổi vị trí vật lý của các object nhưng giữ nguyên
các field không được làm thay đổi kết quả.

Với cùng customer snapshot, cùng active ruleset và cùng `rule_version`,
`precedence` phải tạo ra cùng ordering, rule được chọn, recommendation và
explanation qua các lần chạy lại. Cùng snapshot cộng cùng rule version phải cho
identical ordering/output; khác source format YAML/JSON không được tạo khác
output.

## 9. Missing feature

Nếu rule cần một field nhưng field đó không có trong customer snapshot, rule đó
không được coi là match. Hệ thống phải:

1. Ghi trạng thái `NOT_EVALUATED_MISSING_FEATURE`.
2. Ghi rõ tên field bị thiếu trong record/metadata của lần đánh giá, giữ nguyên
   field name để downstream truy vết.
3. Không coi missing feature là `true`, không tự điền giá trị mặc định và không
   suy diễn persona.
4. Tiếp tục xét rule kế tiếp theo `precedence`.

Trong production v1, condition field duy nhất là `segment`, nhưng quy tắc này
áp dụng cho mọi field hợp lệ được phê duyệt trong các version sau. Nếu không còn
rule nào đánh giá được hoặc khớp, kết quả đi tới fallback; missing feature không
được biến thành một match giả.

Missing condition field phải đánh dấu rule
`NOT_EVALUATED_MISSING_FEATURE`, ghi rõ field path của condition bị thiếu và
tiếp tục precedence. Missing hoặc null field được yêu cầu riêng bởi
`explanation_template` của rule đã match cũng được xử lý như vậy: rule không
eligible cho output, hệ thống record `NOT_EVALUATED_MISSING_FEATURE` cùng
placeholder name/path, rồi tiếp tục xét rule kế tiếp. Không được render
explanation rỗng hoặc bịa khi thiếu evidence. Nếu không có rule phía sau match,
hệ thống trả complete deterministic fallback theo contract bên dưới.

Placeholder malformed hoặc unknown là configuration validation error trước
activation, không phải runtime fallback. Cấu hình có placeholder ngoài allowlist
phải bị reject cùng field path của `explanation_template`; không được chờ tới lúc
render để biến lỗi cấu hình thành fallback.

## 10. Fallback contract

Fallback là recommendation contract hoàn chỉnh khi không có rule `enabled` nào
đủ điều kiện khớp customer. Fallback không che giấu lỗi cấu hình hoặc lỗi
snapshot đã bị validation từ chối.

| Field | Giá trị contract |
|---|---|
| `rule_id` | `SYSTEM_FALLBACK` |
| `rule_version` | `version` của active ruleset; artifact hiện tại là `"1.0"` |
| `rank` | `1` |
| `evidence.outcome` | `NO_ELIGIBLE_RULE_MATCHED` |
| `evidence.detail` | `Không có rule đủ điều kiện nào khớp customer.` |
| `recommendation.code` | `GENERAL_OFFER` |
| `recommendation.title` | `Ưu đãi phổ thông` |
| `explanation_template` | `Áp dụng {recommendation.title} vì không có rule đủ điều kiện nào khớp customer.` |
| Rendered `explanation` | `Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer.` |

Contract dạng YAML tương ứng:

```yaml
fallback:
  rule_id: "SYSTEM_FALLBACK"
  rule_version: "1.0"
  rank: 1
  evidence:
    outcome: "NO_ELIGIBLE_RULE_MATCHED"
    detail: "Không có rule đủ điều kiện nào khớp customer."
  recommendation:
    code: "GENERAL_OFFER"
    title: "Ưu đãi phổ thông"
  explanation_template: "Áp dụng {recommendation.title} vì không có rule đủ điều kiện nào khớp customer."
  explanation: "Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer."
```

`rule_version` phải luôn phản ánh active `version`, không được giữ một version
cũ khi fallback của ruleset mới được trả về. `explanation` đã render không còn
placeholder chưa thay thế.

## 11. Validation và activation

Validator phải kiểm tra toàn bộ configuration trước activation. Các lỗi sau
đều reject complete configuration, không activate một phần:

| Trường hợp | Kiểm tra |
|---|---|
| `malformed rules` | Rule không phải object hoặc thiếu/thừa field, sai kiểu dữ liệu, `conditions.all` rỗng/sai cấu trúc, recommendation/template malformed; `explanation_template` rỗng hoặc chỉ có khoảng trắng. |
| `duplicate IDs` | Hai production rule có cùng `rule_id`, hoặc ID không duy nhất trong ruleset. |
| `unsupported operators` | `operator` khác `eq` trong production v1. |
| `undefined fields` | Condition field khác `segment`, hoặc tham chiếu template không thuộc field contract được phê duyệt. |
| `excluded personas` | Production rule tham chiếu `New Customer`, `Family`, `Business Traveler` hoặc `Golf Lover`. |
| `overlapping persona sets` | Một persona xuất hiện đồng thời trong `supported_personas` và `excluded_personas`. |
| Malformed fallback | Thiếu field, sai kiểu, sai `SYSTEM_FALLBACK`, sai active `rule_version`, sai `rank: 1`, evidence, recommendation, template hoặc rendered explanation. |

Validator cũng phải kiểm tra `precedence`, rule mapping, `version`, uniqueness
của ID và exact persona partition. Mọi lỗi phải được record cùng field path cụ
thể, ví dụ `rules[0].conditions.all[0].operator` hoặc
`excluded_personas[0].persona`, để `S3-DATA-01` có thể quarantine cấu hình và
debug mà không đoán vị trí lỗi.

Nếu validation fail, hệ thống giữ last valid version đang active và không dùng
configuration lỗi để sinh output. Một config hợp lệ phải được activate như một
đơn vị hoàn chỉnh: YAML/JSON equivalent, persona partition, production rules,
precedence và fallback cùng pass validation.

## 12. Versioning, reload và rollback

- Mọi thay đổi ảnh hưởng contract, gồm persona partition, rule ID, priority,
  mapping, operator, field, precedence, fallback hoặc explanation contract,
  phải increment `version`.
- `version` phải được lưu cùng output qua `rule_version`; không sửa ngầm output
  lịch sử khi phát hành version mới.
- Config hợp lệ có thể `reload` mà không sửa source code hoặc Business Rule
  hardcode. Reload chỉ được hoàn tất sau khi parse, kiểm tra YAML/JSON equivalence
  và validate toàn bộ configuration.
- Config không hợp lệ không được thay thế active config trong lúc `reload`.
  Active version và output contract trước đó vẫn được giữ nguyên.
- `rollback` phải khôi phục prior valid version, bao gồm production matrix,
  precedence và fallback tương ứng. Với cùng snapshot, rollback phải khôi phục
  output của version trước, không tạo kết quả phụ thuộc thời điểm reload.

Với cùng snapshot và cùng `rule_version`, kết quả phải tái lập: cùng rule ID,
recommendation, rank, fallback nếu có và explanation. Thay đổi version là cách
duy nhất để công bố thay đổi contract-affecting có chủ đích.

## 13. Handoff và acceptance checklist cho `S3-DATA-01`

- [ ] Đọc YAML làm source-of-truth và giữ JSON là equivalent mirror.
- [ ] Chứng minh parsed objects của YAML và JSON identical.
- [ ] Validate root schema, required types, exact supported/excluded persona sets
      và disjoint constraint.
- [ ] Từ chối production rule dùng excluded persona; giữ `New Customer` ngoài
      production cho tới khi Team A lifecycle/timezone gate đóng.
- [ ] Validate đủ năm rule production, unique `rule_id`, exact code/title và
      `enabled`/priority mapping.
- [ ] Chỉ cho phép operator `eq` và field `segment` trong v1.
- [ ] Áp dụng `precedence` `priority DESC`, sau đó `rule_id ASC`; output cùng
      snapshot/rule version phải tất định.
- [ ] Ghi `NOT_EVALUATED_MISSING_FEATURE` cùng tên field, không coi missing là
      true và tiếp tục rule kế tiếp.
- [ ] Reject `explanation_template` rỗng hoặc chỉ có khoảng trắng trước khi
      activate; có test riêng trong `S3-DATA-01` chứng minh validator từ chối
      cấu hình này.
- [ ] Validate complete fallback với `SYSTEM_FALLBACK`, active `rule_version`,
      `rank: 1`, `NO_ELIGIBLE_RULE_MATCHED`, detail, `GENERAL_OFFER`,
      `Ưu đãi phổ thông` và explanation đã render.
- [ ] Reject toàn bộ config lỗi trước activation, record field-path errors, giữ
      last valid version; kiểm thử `versioning`, `reload` và `rollback`.
- [ ] Xác nhận `REC-NEW-001`/`WELCOME_PROMOTION` chỉ là conditional draft-only
      và absent from active files.
- [ ] Không triển khai hoặc thay đổi Rule Processor runtime trong Task
      `S3-C360-02`; runtime implementation thuộc `S3-DATA-01`.

## Tài liệu tham chiếu

- [Recommendation Strategy v1.0](recommendation_strategy_v1.md)
- [Recommendation rules YAML](recommendation_rules_v1.yaml)
- [Recommendation rules JSON](recommendation_rules_v1.json)
- [Segmentation Rule Definition Sprint 2](../../sprint2/vuong020304/segmentation_rule_definition.md)
- [Sprint 3 Recommendation API backlog](../../../BACKLOG/SPRINT_3_RECOMMENDATION_API.md)
