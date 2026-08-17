# S3-ANL-02 - Customer Intelligence API v1.0 Runtime

| Trường | Giá trị |
|---|---|
| **Task** | `S3-ANL-02` - Triển khai Customer Intelligence API v1.0 |
| **Trạng thái** | `IN PROGRESS - RELEASE BLOCKED`; không đánh dấu `DONE` |
| **Contract public canonical** | [`team-c-api-contract/openapi.yaml`](../../../team-c-api-contract/openapi.yaml) |
| **Đặc tả API** | [`S3-ANL-01`](customer_intelligence_api_v1_draft.md) |
| **Nguồn dữ liệu** | Customer Profile + Feature Dataset Sprint 1, Customer Score Dataset Sprint 2, Recommendation Dataset Sprint 3 |

## 1. Quyết định cần có trước khi nghiệm thu hoặc phát hành S3-ANL-02

### P0 - Regression trên dev: validator không còn khóa ma trận quy tắc phát hành v1

Commit `868417f` đã xóa `_PINNED_MATRIX_VERSION`, `_PINNED_PRODUCTION_MATRIX` và
`_validate_pinned_production_matrix()` khỏi
`src/customer_intelligence/recommendations/rules.py`. Cùng commit đó thay test
`test_load_rules_pins_production_matrix_for_released_version`, vốn đòi reject,
bằng `test_load_rules_uses_ruleset_mapping_for_released_version`, vốn khẳng định
`CUSTOM_VIP_OFFER` tại version `1.0` phải load thành công.

#### Dẫn chứng chạy lại hiện tại

Probe đọc YAML canonical, tạo từng bản JSON trong thư mục tạm và gọi trực tiếp
`load_rules()`. Cả bảy config đều khai `version: "1.0"`, vẫn thỏa schema cấu trúc
và đều được **ACCEPTED**:

| # | Biến đổi ruleset | Kết quả validator |
|---:|---|---|
| 1 | `rules: []` | `ACCEPTED` |
| 2 | Chỉ giữ `REC-VIP-001` | `ACCEPTED` |
| 3 | VIP nhận `WIN_BACK_OFFER` | `ACCEPTED` |
| 4 | Đảo priority: Churn Risk `1`, Potential `9999` | `ACCEPTED` |
| 5 | Remap VIP sang Inactive, gồm cả condition `segment` | `ACCEPTED` |
| 6 | Cả năm rule có `enabled: false` | `ACCEPTED` |
| 7 | Thay cả năm bằng rule ID và recommendation code tự tạo, duy nhất | `ACCEPTED` |

Như vậy validator hiện chỉ kiểm cấu trúc từng rule, không kiểm tập năm quy tắc phát
hành hay ánh xạ đã phát hành của v1. Lệnh sau tái lập chính xác việc gỡ cơ chế bảo vệ
và đổi kỳ vọng của test:

```text
git show 868417f -- src/customer_intelligence/recommendations/rules.py tests/unit/test_recommendation_rules.py
```

Đây vi phạm trực tiếp [Rule Schema](../vuong020304/recommendation_rule_schema.md):
dòng 317–326 yêu cầu validator kiểm `precedence`, rule mapping, version, uniqueness
ID, persona partition và activate toàn bộ production rules; checklist dòng 356–357
yêu cầu đúng năm production rule, `rule_id` duy nhất, code/title chính xác và ánh xạ
`enabled`/priority chính xác.

**Tác động.** `S3-DATA-02` có thể phát hành Recommendation Dataset `COMPLETE` mang
`rule_version: "1.0"` nhưng chứa offer chưa được phê duyệt. API v1 chỉ đọc và chiếu
(project) Dataset đó. `code` và `title` trong OpenAPI là `string`, không có enum, nên
response vẫn có thể là `HTTP 200` và đúng schema trong khi nội dung nghiệp vụ sai.
Do đó Team C/API có thể nhận offer ngoài ma trận quy tắc phát hành, Dashboard có thể
hiển thị recommendation sai contract, và tải lại/khôi phục không còn chứng minh được
ánh xạ v1 đã review. Toàn bộ test xanh không phải bằng chứng contract: regression test
bảo vệ ma trận đã bị đổi cùng commit.

### P1 - Bất biến fallback bị nới bằng input Score Dataset không thể phát hành

`src/customer_intelligence/pipelines/sprint3.py` hiện dựng `fallback_personas` từ
toàn bộ `ruleset["excluded_personas"]`, rồi so fallback với tập đó. Integration test
`test_canonical_fallback_invariant_uses_excluded_personas` sửa Score Dataset thành
`segment = "Family"`, tính lại checksum, chạy pipeline và khẳng định invariant
`APPLIED` cùng `SYSTEM_FALLBACK`.

Đây là đầu vào sai contract. [Segmentation Framework](../vuong020304/segmentation_framework.md)
dòng 28–29 quy định mỗi customer hợp lệ chỉ nhận đúng một trong sáu segment và không
được trả giá trị ngoài tập. [Customer Persona Experiment](../vuong020304/customer_persona_experiment.md)
dòng 77–84 ghi `Family Traveler` là *not evaluable*: chưa có `party_size`,
`child_count`, `family_room_signal` hoặc approved persona feature definition.

P1 chưa làm hỏng Dataset Sprint 2 hợp lệ hiện nay: giao giữa sáu segment được phép
và `excluded_personas` hiện chỉ là `New Customer`. Tuy nhiên test đang hợp thức hóa
đầu vào upstream bất khả thi và bỏ một điểm chặn: nếu segment sai lọt vào, bất biến
canonical trước đây sẽ fail, còn logic hiện tại có thể coi fallback là đúng. Với bộ
quy tắc canonical v1, bất biến phải quay về tập customer có `segment = "New Customer"`;
test phải dùng dữ liệu Customer Score Dataset hợp lệ.

### Đề nghị Lead quyết

1. Xác nhận việc bỏ khóa ma trận v1 là chủ ý hay regression. Nếu không chủ ý: khôi
   phục khóa chính xác ma trận cho version `1.0`, bỏ test chấp nhận ánh xạ tùy biến và thêm
   test pipeline chứng minh ruleset v1 bị thay đổi không thể phát hành Dataset.
2. Khôi phục bất biến fallback về `New Customer` cho canonical v1, đồng thời thay
   test dùng `Family` bằng dữ liệu Customer Score Dataset hợp lệ.
3. Audit mọi Recommendation Dataset sinh từ `868417f`: tệp đầu ra (artifact) khai
   `rule_version: "1.0"` nhưng `ruleset_checksum` khác checksum canonical không được
   API v1 hoặc Team C sử dụng cho đến khi có bằng chứng phát hành hoặc Dataset được xây
   lại sau khi P0 được khôi phục.
4. Nếu bỏ khóa là chủ ý, đây là thay đổi Rule Schema và quản trị phát hành. Cần sửa
   contract và acceptance trước; không chuyển trách nhiệm kiểm soát mapping sang
   OpenAPI hoặc riêng API v1.

**Kết luận trạng thái.** Lớp chạy thực thi (runtime) có thể tiếp tục phát triển và kiểm thử bằng fixture.
Tuy nhiên không nghiệm thu, phát hành, triển khai, refresh Dashboard hoặc tích hợp Team C
bằng Dataset thật cho đến khi Lead quyết và P0/P1 được xử lý.

## 2. Phạm vi runtime đã triển khai

API công bố đúng ba route trong OpenAPI canonical:

```text
GET /v1/customer/{id}/summary
GET /v1/customer/{id}/insight
GET /v1/customer/{id}/recommendation
```

Runtime chỉ đọc tệp đầu ra đã phát hành (artifact); không gọi trực tiếp API Team A, không tính lại
metric, score, segment, recommendation, fallback hoặc explanation. Sprint 2 API giữ
nguyên envelope và error code riêng; v1 không tái sử dụng boundary đó.

Mọi response v1 dùng `{data, meta, error}`. `meta` luôn có đúng bốn field
`as_of_date`, `data_version`, `rule_version`, `request_id`. Error code v1 chỉ gồm
`INVALID_CUSTOMER_ID` (400), `CUSTOMER_NOT_FOUND` (404), `DATA_NOT_READY` (409) và
`INTERNAL_ERROR` (500).

## 3. Kiểm soát tính toàn vẹn tệp đầu ra

Trước khi project bất kỳ response thành công nào, runtime kiểm ba snapshot cùng mô
tả một lần chạy dữ liệu:

| Artifact | Vai trò | Kiểm soát chính |
|---|---|---|
| Source Snapshot | Customer Profile và Feature Dataset Sprint 1 | Customer tồn tại/quarantine, `as_of_date`, `data_version` |
| Score Snapshot | Customer Score Dataset Sprint 2 | score/segment đã publish, `source_run_id`, `as_of_date`, `data_version` |
| Recommendation Snapshot | Recommendation Dataset và report Sprint 3 | report `COMPLETE`, checksum Dataset, lineage, rule version và evidence schema |

Ba snapshot phải khớp `source_run_id`, `score_dataset_run_id`, `as_of_date` và
`data_version` theo nguồn gốc dữ liệu (lineage) tương ứng. Lệch lineage, checksum,
schema, version hay metadata là **tệp đầu ra bị hỏng** và trả `500 INTERNAL_ERROR`, không trả kết quả ghép
nửa vời.

Mỗi **dòng dữ liệu (row)** của Recommendation Dataset phải có đúng một dòng Customer
Score Dataset cùng `customer_id` và cùng `segment`. Thiếu dòng Score hoặc lệch segment
là tệp đầu ra bị hỏng của toàn bộ lần chạy: mọi route v1 trả `500 INTERNAL_ERROR`, kể cả
khi request nhắm tới customer khác đang hợp lệ. Runtime chỉ đối chiếu giá trị đã phát
hành; không tự tính lại segment.

`DATA_NOT_READY` chỉ dùng khi lần chạy chưa cấu hình hoặc tệp đầu ra chưa được phát hành.
Với ID hợp lệ, customer thiếu Score hoặc Recommendation row trong snapshot hợp lệ trả
`409`. Với ID không tồn tại hoặc customer bị quarantine trong Source Snapshot, API trả
`404` trước khi kiểm readiness của snapshot hạ nguồn.

## 4. Projection, version và PII

Projection dùng whitelist tường minh. API chỉ trả các field có trong OpenAPI: profile
rút gọn, năm feature, segment, RFM score, favorite hotel/location, recommendation
hạng 1, evidence và explanation. Không có đường trả email, phone, birthday, gender,
nationality, timestamp Profile, evaluation trace hoặc dữ liệu nguồn thô.

`segment.rule_version` là version quy tắc segmentation Sprint 2. `meta.rule_version`
và các `rule_version` phía recommendation là version ruleset recommendation Sprint 3.
Hai version này là hai định danh khác nhau và không được hoán đổi.

## 5. Bằng chứng triển khai và giới hạn

`tests/api/test_v1_customer_intelligence.py` kiểm envelope, request ID, ba route,
fallback, PII, ánh xạ 400/404/409/500, enum đóng, tệp đầu ra lỗi, checksum, lineage,
evidence schema, khác version, dòng Recommendation không có Score row và regression Sprint 2.
Baseline sau thay đổi: `127 passed` cho module v1; full suite `817 passed`.

Các test chứng minh runtime chiếu tệp đầu ra đúng schema và từ chối tệp đầu ra lỗi.
Chúng **không** chứng minh ruleset hoặc Recommendation Dataset production đúng nghiệp
vụ. Việc đó vẫn phụ thuộc validator `S3-DATA-01`; P0/P1 ở mục 1 là release blocker.

## 6. Ngoài phạm vi

Không thay đổi OpenAPI canonical, rule validator, S3-DATA-02 pipeline, Dashboard,
authentication, Docker hoặc ingestion Team A. Swagger/API Guide phát hành thuộc
`S3-ANL-03`.
