# S3-DOC-02: Recommendation Rule Document v1.0

| Trường | Giá trị |
|---|---|
| **Task** | `S3-DOC-02` - Phát hành Rule Document |
| **Owner** | Cao Đặng Quốc Vương |
| **Phiên bản** | `1.0` |
| **Trạng thái** | `DONE` |
| **Canonical YAML** | [recommendation_rules_v1.yaml](recommendation_rules_v1.yaml) |

## 1. Source of truth và phạm vi

YAML là source-of-truth được chỉnh sửa và review. JSON là mirror tương đương
cho consumer cần JSON; parse hai file phải tạo cùng object, không tạo biến thể
business rule khác. Runtime production dùng cùng nội dung ruleset v1.0.

Document này phát hành contract của năm production rule hiện hành. Không thay
đổi runtime, production ruleset hoặc business rule.

## 2. Schema v1

Root schema có đúng các field: `version`, `supported_personas`,
`excluded_personas`, `precedence`, `rules`, `fallback`.

Mỗi production rule có đúng các field: `rule_id`, `enabled`, `priority`,
`persona`, `conditions`, `recommendation`, `explanation_template`. `conditions`
chỉ có `all`; mỗi condition có `field`, `operator`, `value`; recommendation có
`code`, `title`.

Operator v1 chỉ là `segment` `eq` `<persona>`. Mọi condition của production
rule phải dùng `field: "segment"`, `operator: "eq"` và value bằng persona của
rule. Operator khác `eq` hoặc field chưa định nghĩa bị reject trước activation.

## 3. Persona và feature definition

### Supported personas

| Persona | Feature definition hoàn chỉnh cho v1 |
|---|---|
| `VIP` | Customer Score Dataset: `segment`, `customer_score`, `recency_score`, `frequency_score`, `monetary_score`; score là integer, không null cho eligible explanation. |
| `High Value` | Customer Score Dataset: `segment`, `customer_score`; score là integer, không null cho eligible explanation. |
| `Churn Risk` | Customer Score Dataset: `segment`; Customer Feature Dataset: `days_since_last_booking` là integer days, không null cho eligible explanation. |
| `Inactive` | Customer Score Dataset: `segment`; Customer Feature Dataset: `days_since_last_booking` là integer days, không null cho eligible explanation. |
| `Potential` | Customer Score Dataset: `segment` là approved primary segment, không null cho eligible output. |

### Excluded personas

| Persona | Missing feature definition | Trạng thái v1 |
|---|---|---|
| `New Customer` | `customer_lifecycle_and_timezone_semantics` | Chờ `created_at` canonical, lifecycle/null semantics và timezone `UTC+07:00`. |
| `Family` | `family_travel_signal` | Chưa có feature family được phê duyệt. |
| `Business Traveler` | `business_travel_signal` | Chưa có feature business travel được phê duyệt. |
| `Golf Lover` | `golf_interest_signal` | Chưa có feature interest/activity golf được phê duyệt. |

`supported_personas` và `excluded_personas` không giao nhau. Production rule
chỉ dùng `supported_personas`; không dùng proxy để suy diễn excluded persona.

## 4. Production rule matrix

| Priority | Persona | Condition | Rule ID | Code / title | Explanation và lý do nghiệp vụ |
|---:|---|---|---|---|---|
| 600 | `Churn Risk` | `segment eq "Churn Risk"` | `REC-CHURN-001` | `WIN_BACK_OFFER` / Win-back Offer | Dùng recency `days_since_last_booking`; ưu tiên kéo customer quay lại trước khi trở thành Inactive. |
| 500 | `VIP` | `segment eq "VIP"` | `REC-VIP-001` | `LUXURY_PACKAGE` / Luxury Resort Package | Dùng `customer_score` và RFM; duy trì loyalty của nhóm giá trị cao, không suy diễn sở thích luxury. |
| 400 | `High Value` | `segment eq "High Value"` | `REC-HIGH-VALUE-001` | `PREMIUM_UPGRADE` / Premium Stay Upgrade | Dùng `customer_score`; tạo cơ hội upsell cho customer giá trị tốt chưa đạt VIP. |
| 200 | `Inactive` | `segment eq "Inactive"` | `REC-INACTIVE-001` | `REACTIVATION_OFFER` / Reactivation Offer | Dùng recency `days_since_last_booking`; kích hoạt lại customer không có booking hợp lệ lâu dài. |
| 100 | `Potential` | `segment eq "Potential"` | `REC-POTENTIAL-001` | `DISCOVERY_OFFER` / Discovery Offer | Dùng primary segment; nuôi dưỡng customer hợp lệ chưa có tín hiệu chuyên biệt. |

Precedence là `priority DESC`, sau đó `rule_id ASC`. Processor sắp xếp theo hai
khóa này, không dựa vào physical order trong file; match enabled đầu tiên trả
`rank: 1`.

## 5. Fallback

Khi không có enabled rule đủ điều kiện, output đầy đủ là:

| Field | Giá trị |
|---|---|
| `rule_id` | `SYSTEM_FALLBACK` |
| `rule_version` | active `version`, hiện là `1.0` |
| `rank` | `1` |
| `evidence.outcome` | `NO_ELIGIBLE_RULE_MATCHED` |
| `evidence.detail` | `Không có rule đủ điều kiện nào khớp customer.` |
| `recommendation.code` | `GENERAL_OFFER` |
| `recommendation.title` | `Ưu đãi phổ thông` |
| `explanation` | `Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer.` |

Fallback là response hợp lệ cho customer không match rule, không che giấu lỗi
cấu hình hoặc lỗi snapshot.

## 6. Validation và missing feature

Malformed configuration bị reject trước activation: syntax invalid, root/rule
schema sai, duplicate ID, operator hoặc field không hỗ trợ, excluded persona,
persona overlap, placeholder/fallback malformed đều không được activate.
Processor giữ **last-valid** config đang active; không sinh output từ candidate
lỗi.

Missing feature không phải malformed configuration. Nếu condition hoặc
explanation cần field bị thiếu/null, trace rule là
`NOT_EVALUATED_MISSING_FEATURE`, ghi tên field, rồi **tiếp tục xét rule kế tiếp**
Không được mặc định, bịa evidence hoặc suy diễn persona.

## 7. Versioning, reload và rollback

Thay đổi contract-affecting như persona partition, rule ID, priority, mapping,
operator, field, precedence, fallback hoặc explanation phải tăng `version`.
Reload parse và validate toàn bộ candidate trước khi activate; config invalid
không thay active version. Rollback khôi phục prior valid version, production
matrix, precedence, fallback và output tái lập của version đó cho cùng snapshot.

## 8. Giới hạn v1

`New Customer` chưa là production rule; `REC-NEW-001` / `WELCOME_PROMOTION` là
conditional draft-only đến khi lifecycle/timezone gate đóng. `Family`, `Business
Traveler` và `Golf Lover` là ba persona thử nghiệm bị excluded, không phải
production rule cho đến khi có feature definition được phê duyệt.

## 9. Evidence liên kết

- [Recommendation Rule Schema](recommendation_rule_schema.md)
- [Recommendation Rule Review](recommendation_rule_review.md)
- [Canonical Recommendation Rules YAML](recommendation_rules_v1.yaml)
- [Recommendation Rules JSON Mirror](recommendation_rules_v1.json)
- [S3-DATA-04 Rule Reload Evidence](../toan/s3_data_04_rule_reload_evidence.md)
