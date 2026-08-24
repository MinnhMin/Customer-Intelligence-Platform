# S3-C360-03 - Recommendation Rule Review

## Mục đích

Tài liệu này ghi nhận việc review business rule Recommendation v1.0 bằng các
kịch bản đại diện, bao gồm cả đường đi thành công, fallback, thiếu feature,
precedence và lỗi cấu hình. Kịch bản được đối chiếu với ruleset đang hoạt động
trong `recommendation_rules_v1.yaml`; không thay đổi Rule Processor hoặc mapping
production trong quá trình review.

## Snapshot và contract chung

- `rule_version = 1.0`
- Active production personas chính xác là `VIP`, `High Value`, `Churn Risk`,
  `Inactive` và `Potential`.
- `supported_personas` không bao gồm persona ngoài năm giá trị production trên.
- `excluded_personas` gồm `New Customer`, `Family`, `Business Traveler` và
  `Golf Lover`; các tập supported và excluded không giao nhau.
- Precedence: `priority DESC`, sau đó `rule_id ASC`.
- Mỗi customer hợp lệ nhận tối đa một recommendation chính với `rank = 1`.
- Explanation phải nêu offer được chọn và evidence thực tế từ segment, score hoặc
  feature; không được tự tạo persona hoặc suy diễn feature.
- Fallback chỉ dành cho customer hợp lệ chưa có rule đủ điều kiện. Fallback không
  che giấu lỗi config/data, malformed rules, snapshot không nhất quán hoặc artifact
  không đọc được.

## Ma trận rule production

| Priority | Rule ID | Persona | Recommendation code | Recommendation title |
|---:|---|---|---|---|
| 600 | `REC-CHURN-001` | `Churn Risk` | `WIN_BACK_OFFER` | `Win-back Offer` |
| 500 | `REC-VIP-001` | `VIP` | `LUXURY_PACKAGE` | `Luxury Resort Package` |
| 400 | `REC-HIGH-VALUE-001` | `High Value` | `PREMIUM_UPGRADE` | `Premium Stay Upgrade` |
| 200 | `REC-INACTIVE-001` | `Inactive` | `REACTIVATION_OFFER` | `Reactivation Offer` |
| 100 | `REC-POTENTIAL-001` | `Potential` | `DISCOVERY_OFFER` | `Discovery Offer` |

`REC-NEW-001` và `WELCOME_PROMOTION` không phải production mapping của v1.
Chúng chỉ là conditional drafts cho tới khi đóng đủ gate lifecycle/timezone của
`New Customer`.

## RR-01 - Churn Risk win-back

**Facts and expected result:** `segment="Churn Risk"`, `days_since_last_booking=200` -> `REC-CHURN-001`, `WIN_BACK_OFFER`; explanation contains recency and Churn Risk evidence.

**Mục tiêu:** Xác nhận customer thuộc Churn Risk nhận offer win-back và explanation
giữ evidence recency.

**Input:** `segment="Churn Risk"`, `days_since_last_booking=200`.

**Rule basis:** Rule `REC-CHURN-001` có priority `600` và match primary segment
`Churn Risk`.

**Expected/actual:** `rule_id=REC-CHURN-001`, `code=WIN_BACK_OFFER`, `rank=1`,
`rule_version=1.0`. Explanation mẫu là `Gợi ý Win-back Offer vì customer thuộc
Churn Risk; booking hợp lệ gần nhất cách as_of_date 200 ngày.`; explanation có
evidence recency `200` và Churn Risk.

**Ý nghĩa kinh doanh:** Ưu tiên kéo customer quay lại trước khi chuyển sang
Inactive.

**Bằng chứng liên quan:** Rule processor production-matrix assertion của Task 2.

**Kết quả: PASS** *(verified by Task 2 focused and acceptance tests)*

## RR-02 - VIP luxury package

**Facts and expected result:** `segment="VIP"`, `customer_score=83`, `recency_score=5`, `frequency_score=4`, `monetary_score=4` -> `REC-VIP-001`, `LUXURY_PACKAGE`; explanation contains score and all RFM components.

**Mục tiêu:** Xác nhận customer VIP nhận offer đúng mapping và explanation có đủ
customer score cùng ba component RFM.

**Input:** `segment="VIP"`, `customer_score=83`, `recency_score=5`,
`frequency_score=4`, `monetary_score=4`.

**Rule basis:** Rule `REC-VIP-001` có priority `500` và match segment `VIP`.

**Expected/actual:** `rule_id=REC-VIP-001`, `code=LUXURY_PACKAGE`, `rank=1`,
`rule_version=1.0`. Explanation mẫu là `Gợi ý Luxury Resort Package vì customer
thuộc VIP, có customer_score = 83 và RFM evidence 5/4/4.`; explanation có score
`83` và đầy đủ `recency_score=5`, `frequency_score=4`, `monetary_score=4`.

**Ý nghĩa kinh doanh:** Duy trì loyalty và khai thác giá trị cao đã được chứng minh
bởi score dataset; tên offer không phải suy luận sở thích luxury.

**Bằng chứng liên quan:** Rule processor production-matrix assertion của Task 2.

**Kết quả: PASS** *(verified by Task 2 focused and acceptance tests)*

## RR-03 - High Value chưa đạt VIP

**Facts and expected result:** `segment="High Value"`, `customer_score=50` -> `REC-HIGH-VALUE-001`, `PREMIUM_UPGRADE`; explanation states the customer is not VIP.

**Mục tiêu:** Xác nhận High Value được upsell nhưng không bị diễn giải thành VIP.

**Input:** `segment="High Value"`, `customer_score=50`.

**Rule basis:** Rule `REC-HIGH-VALUE-001` có priority `400` và match segment
`High Value`.

**Expected/actual:** `rule_id=REC-HIGH-VALUE-001`, `code=PREMIUM_UPGRADE`,
`rank=1`, `rule_version=1.0`. Explanation mẫu là `Gợi ý Premium Stay Upgrade vì
customer thuộc High Value với customer_score = 50; segment chưa đạt điều kiện
VIP.`; explanation states customer chưa đạt điều kiện VIP.

**Ý nghĩa kinh doanh:** Tạo cơ hội nâng cấp cho customer có giá trị tốt nhưng vẫn
giữ ranh giới với persona VIP.

**Bằng chứng liên quan:** Rule processor production-matrix assertion của Task 2.

**Kết quả: PASS** *(verified by Task 2 focused and acceptance tests)*

## RR-04 - Inactive reactivation

**Facts and expected result:** `segment="Inactive"`, `days_since_last_booking=366` -> `REC-INACTIVE-001`, `REACTIVATION_OFFER`; explanation contains recency evidence.

**Mục tiêu:** Xác nhận customer đã quá ngưỡng hoạt động nhận offer reactivation và
explanation ghi nhận recency.

**Input:** `segment="Inactive"`, `days_since_last_booking=366`.

**Rule basis:** Rule `REC-INACTIVE-001` có priority `200` và match segment
`Inactive`.

**Expected/actual:** `rule_id=REC-INACTIVE-001`, `code=REACTIVATION_OFFER`,
`rank=1`, `rule_version=1.0`. Explanation mẫu là `Gợi ý Reactivation Offer vì
customer thuộc Inactive; booking hợp lệ gần nhất cách as_of_date 366 ngày.`;
explanation contains recency evidence `366`.

**Ý nghĩa kinh doanh:** Kích hoạt lại customer đã không có booking hợp lệ trong
thời gian dài.

**Bằng chứng liên quan:** Rule processor production-matrix assertion của Task 2.

**Kết quả: PASS** *(verified by Task 2 focused and acceptance tests)*

## RR-05 - Potential discovery

**Facts and expected result:** `segment="Potential"` -> `REC-POTENTIAL-001`, `DISCOVERY_OFFER`; explanation does not invent a persona or feature.

**Mục tiêu:** Xác nhận Potential nhận nurture tổng quát mà không được gán thêm
persona hoặc feature chưa có.

**Input:** `segment="Potential"`.

**Rule basis:** Rule `REC-POTENTIAL-001` có priority `100` và match segment
`Potential`.

**Expected/actual:** `rule_id=REC-POTENTIAL-001`, `code=DISCOVERY_OFFER`,
`rank=1`, `rule_version=1.0`. Explanation dùng evidence segment hiện có và nêu
customer chưa khớp nhóm ưu tiên chuyên biệt; không invent persona, interest hoặc
feature.

**Ý nghĩa kinh doanh:** Nuôi dưỡng customer hợp lệ chưa có tín hiệu chuyên biệt.

**Bằng chứng liên quan:** Rule processor production-matrix assertion của Task 2.

**Kết quả: PASS** *(verified by Task 2 focused and acceptance tests)*

## RR-06 - New Customer remains excluded

**Facts and expected result:** `segment="New Customer"` -> `SYSTEM_FALLBACK`, `GENERAL_OFFER`; `REC-NEW-001` and `WELCOME_PROMOTION` remain inactive conditional drafts.

**Mục tiêu:** Xác nhận New Customer không được activate trước khi lifecycle/timezone
gate đóng.

**Input:** `segment="New Customer"`.

**Rule basis:** `New Customer` nằm trong `excluded_personas`, không có production
rule match persona này. `REC-NEW-001` và `WELCOME_PROMOTION` remain inactive
conditional drafts.

**Expected/actual:** `rule_id=SYSTEM_FALLBACK`, `code=GENERAL_OFFER`, `rank=1`,
`rule_version=1.0`, `evidence.outcome=NO_ELIGIBLE_RULE_MATCHED`. Explanation được
render từ fallback template: `Áp dụng Ưu đãi phổ thông vì không có rule đủ điều
kiện nào khớp customer.`

**Ý nghĩa kinh doanh:** Không biến thiếu lifecycle/timezone semantics thành output
production và không suy diễn New Customer từ một segment chưa được hỗ trợ.

**Bằng chứng liên quan:** Executed Task 2 evidence:
`test_new_customer_remains_excluded_and_receives_fallback` (passed in the focused
contract suite).

**Kết quả: PASS** *(verified by Task 2 focused and acceptance tests)*

## RR-07 - Unknown segment fallback

**Facts and expected result:** `segment="Unknown"` -> full fallback with `NO_ELIGIBLE_RULE_MATCHED`, rank `1`, rule version `1.0`, code/title, and rendered explanation.

**Mục tiêu:** Xác nhận customer hợp lệ có segment không khớp rule nhận đủ fallback
contract, không nhận output rỗng hoặc fallback thiếu metadata.

**Input:** `segment="Unknown"`.

**Rule basis:** Không rule production nào match `Unknown`; tất cả rule được đánh giá
`NOT_MATCHED`, sau đó hệ thống dùng fallback.

**Expected/actual:** Full fallback gồm `rule_id=SYSTEM_FALLBACK`,
`rule_version=1.0`, `rank=1`, `code=GENERAL_OFFER`, `title=Ưu đãi phổ thông`,
`evidence.outcome=NO_ELIGIBLE_RULE_MATCHED`, evidence detail và explanation đã
render `Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer.`

**Ý nghĩa kinh doanh:** Cung cấp offer an toàn cho customer hợp lệ chưa có mapping,
nhưng không dùng fallback để che lỗi config/data.

**Bằng chứng liên quan:** `test_rule_processor_returns_complete_configured_fallback_without_false_missing_data`.

**Kết quả: PASS** *(verified by Task 2 focused and acceptance tests)*

## RR-08 - Missing segment feature

**Facts and expected result:** Facts omit `segment` -> every rule records `NOT_EVALUATED_MISSING_FEATURE`, then returns fallback.

**Mục tiêu:** Xác nhận thiếu condition feature không bị coi là match và trace ghi rõ
thiếu dữ liệu cho mọi active rule.

**Input:** Facts chỉ có các field không bao gồm `segment`, ví dụ
`customer_score=91`.

**Rule basis:** Mỗi active rule cần condition field `segment`. Khi field vắng mặt,
rule ghi `NOT_EVALUATED_MISSING_FEATURE` với `missing_features=["segment"]` và
không được đánh giá condition thành đúng.

**Expected/actual:** Evaluation trace lần lượt ghi
`REC-CHURN-001`, `REC-VIP-001`, `REC-HIGH-VALUE-001`, `REC-INACTIVE-001` và
`REC-POTENTIAL-001` với `NOT_EVALUATED_MISSING_FEATURE`, sau đó trả
`SYSTEM_FALLBACK` với `NO_ELIGIBLE_RULE_MATCHED`.

**Ý nghĩa kinh doanh:** Thiếu feature là trạng thái không đủ điều kiện, không phải
lý do để bịa persona hoặc gửi offer sai.

**Bằng chứng liên quan:** `test_rule_processor_missing_condition_feature_falls_back_with_internal_trace`.

**Kết quả: PASS** *(verified by Task 2 focused and acceptance tests)*

## RR-09 - Deterministic priority tie-break

**Facts and expected result:** Synthetic enabled rules with equal priority select the lexicographically lower rule ID; link `test_rule_processor_skips_disabled_rules_and_sorts_priority_then_rule_id`.

**Mục tiêu:** Xác nhận precedence deterministic khi hai rule enabled cùng priority,
đồng thời rule disabled không tham gia lựa chọn.

**Input:** Synthetic rules `Z-SAME` và `A-SAME` cùng priority `500`, cùng match
`segment="VIP"`, cùng enabled; một rule `DISABLED-HIGH` có priority `900` nhưng
`enabled=false`.

**Rule basis:** Thứ tự chính thức là `priority DESC`, sau đó `rule_id ASC`; do đó
`A-SAME` đứng trước `Z-SAME`, còn `DISABLED-HIGH` bị bỏ qua.

**Expected/actual:** Processor chọn rule ID lexicographically lower `A-SAME`, trả
recommendation code `A_CODE`, và trace đầu tiên ghi disabled rule là `DISABLED`.

**Ý nghĩa kinh doanh:** Cùng snapshot và ruleset phải tạo cùng output, không phụ
thuộc physical order của file cấu hình.

**Bằng chứng liên quan:** `tests/unit/test_recommendation_rules.py::test_rule_processor_skips_disabled_rules_and_sorts_priority_then_rule_id`.

**Kết quả: PASS** *(verified by Task 2 focused and acceptance tests)*

## RR-10 - Configuration rejected before activation

**Facts and expected result:** Malformed, duplicate-ID, unsupported-operator, undefined-field, and excluded-persona configurations are rejected before activation; link their existing validator tests.

**Mục tiêu:** Xác nhận config lỗi không thể thay thế ruleset hợp lệ đang hoạt động
và không bị biến thành fallback thành công.

**Input:** Các biến thể config gồm malformed syntax, duplicate `rule_id`, operator
không hỗ trợ, undefined field/placeholder và rule tham chiếu persona bị loại trừ.

**Rule basis:** Validation phải chạy trước activation; chỉ ruleset hợp lệ mới được
activate. `supported_personas` và `excluded_personas` phải đúng partition canonical
và production rule không được tham chiếu persona excluded.

**Expected/actual:** Tất cả cấu hình trên bị reject với validation error trước khi
activation; active valid ruleset và output trước đó được giữ nguyên. Fallback không
che giấu malformed config, duplicate-ID, unsupported-operator, undefined-field,
excluded-persona hoặc lỗi data.

**Ý nghĩa kinh doanh:** Không phát hành recommendation có vẻ hợp lệ từ cấu hình
không hợp lệ.

**Bằng chứng liên quan:**

- `tests/unit/test_recommendation_rules.py::test_load_rules_rejects_syntax_errors_with_parse_location`
- `tests/unit/test_recommendation_rules.py::test_load_rules_rejects_rule_schema_errors`
- `tests/unit/test_recommendation_rules.py::test_load_rules_rejects_condition_errors`
- `tests/unit/test_recommendation_rules.py::test_load_rules_rejects_persona_partition_errors`
- `tests/unit/test_recommendation_rules.py::test_load_rules_rejects_invalid_rule_templates`
- `tests/unit/test_recommendation_rules.py::test_rule_processor_invalid_reload_preserves_active_version_and_output`

**Kết quả: PASS** *(verified by Task 2 focused and acceptance tests)*

## Quyết định nghiệp vụ

1. Approve năm production rule trong ma trận: `REC-CHURN-001` ->
   `WIN_BACK_OFFER`, `REC-VIP-001` -> `LUXURY_PACKAGE`, `REC-HIGH-VALUE-001` ->
   `PREMIUM_UPGRADE`, `REC-INACTIVE-001` -> `REACTIVATION_OFFER` và
   `REC-POTENTIAL-001` -> `DISCOVERY_OFFER`.
2. Giữ nguyên persona partition: active production personas chính xác là `VIP`,
   `High Value`, `Churn Risk`, `Inactive`, `Potential`; excluded personas là
   `New Customer`, `Family`, `Business Traveler`, `Golf Lover`.
3. Defer `New Customer`: `REC-NEW-001` và `WELCOME_PROMOTION` chỉ là conditional
   drafts cho tới khi Team A xác nhận lifecycle, timezone và null semantics.
4. Giữ precedence chính xác là `priority DESC`, `rule_id ASC`; physical rule order
   không được thay đổi output.
5. Fallback với `SYSTEM_FALLBACK`, `NO_ELIGIBLE_RULE_MATCHED`, rank `1`, active
   rule version, code/title và rendered explanation chỉ áp dụng khi không có rule
   đủ điều kiện. Fallback never hides config/data errors.
6. Không suy diễn Family, Business Traveler, Golf Lover hoặc bất kỳ feature nào
   không có trong snapshot đã được phê duyệt.

## Bằng chứng tự động

Task 2 chạy các lệnh acceptance evidence sau:

```powershell
pytest tests/contract/test_sprint3_recommendation_rule_review.py -q
pytest tests/unit/test_recommendation_rules.py::test_rule_processor_skips_disabled_rules_and_sorts_priority_then_rule_id -q
pytest tests/unit/test_recommendation_rules.py::test_rule_processor_missing_condition_feature_falls_back_with_internal_trace -q
pytest tests/unit/test_recommendation_rules.py::test_load_rules_rejects_condition_errors -q
pytest tests/unit/test_recommendation_validation_report.py tests/integration/test_sprint3_validation_report.py -q
```

Các lệnh trên lần lượt kiểm tra documentation alignment, năm production rule và
New Customer fallback, precedence/tie-break, missing feature, malformed condition
configuration và published-artifact validation. Contract test riêng của artifact
được chạy bằng:

```powershell
pytest tests/contract/test_sprint3_recommendation_rule_review.py::test_review_record_covers_active_rules_and_required_edges -q
```

### Supplemental evidence for RR-07 and RR-10

RR-07's linked fallback test and all six RR-10 linked validator/reload tests
were executed independently and passed:

```powershell
pytest tests/unit/test_recommendation_rules.py::test_rule_processor_returns_complete_configured_fallback_without_false_missing_data -q
pytest tests/unit/test_recommendation_rules.py::test_load_rules_rejects_syntax_errors_with_parse_location -q
pytest tests/unit/test_recommendation_rules.py::test_load_rules_rejects_rule_schema_errors -q
pytest tests/unit/test_recommendation_rules.py::test_load_rules_rejects_condition_errors -q
pytest tests/unit/test_recommendation_rules.py::test_load_rules_rejects_persona_partition_errors -q
pytest tests/unit/test_recommendation_rules.py::test_load_rules_rejects_invalid_rule_templates -q
pytest tests/unit/test_recommendation_rules.py::test_rule_processor_invalid_reload_preserves_active_version_and_output -q
pytest tests/integration/test_sprint3_recommendations.py::test_pipeline_publishes_rule_review_personas_with_evidence -q
```

All seven validator/reload supplemental commands and the end-to-end dataset
persona command passed. The end-to-end command publishes all five supported
personas plus New Customer through the Recommendation pipeline and asserts the
resulting Dataset rows and explanation evidence.

## Kết luận

Review record bao phủ đủ RR-01 đến RR-10, năm active production rules, fallback,
missing feature, deterministic precedence, cấu hình bị reject và production gate
của `New Customer`. Artifact giữ nguyên runtime contract và sẵn sàng cho review
độc lập.
