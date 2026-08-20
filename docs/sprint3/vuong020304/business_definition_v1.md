# S3-DOC-03: Business Definition v1.0

| Trường | Giá trị |
|---|---|
| **Task** | `S3-DOC-03` - Phát hành Business Definition |
| **Owner** | Cao Đặng Quốc Vương |
| **Phiên bản** | `1.0` |
| **Trạng thái** | `DONE` |
| **Schema canonical** | [OpenAPI Team C](../../../team-c-api-contract/openapi.yaml) |

## 1. Nguồn chuẩn và phạm vi

[OpenAPI Team C](../../../team-c-api-contract/openapi.yaml) quyết định field shape,
type, requiredness và range của API v1. Tài liệu này định nghĩa business meaning,
nguồn nghiệp vụ, null policy và usage limit; không thay thế schema đó hoặc thay đổi
runtime/ruleset. API Usage Guide đã chốt metadata response làm nguồn canonical cho
consumer runtime: xem [Customer Intelligence API v1.0 Usage Guide](../minh/customer_intelligence_api_usage_v1.md).

Các công thức Feature và RFM chỉ được tóm tắt và liên kết đến [Business Definition
Sprint 1](../../sprint1/minh/business_definition.md), [Segmentation Rule
Definition](../../sprint2/vuong020304/segmentation_rule_definition.md) và [Score
Formula RFM-only](../../sprint2/minh/score_formula.md). Recommendation dùng
[Recommendation Strategy v1.0](recommendation_strategy_v1.md) và [Recommendation
Rule Document v1.0](recommendation_rule_document_v1.md).

## 2. Envelope dùng chung

Ba data endpoint trả `{data, meta, error}`. Khi thành công, `data` có payload và
`error = null`. Khi lỗi, `data = null`; `meta` vẫn có `request_id` để truy vết và
metadata snapshot là best-effort. Hai route tài liệu `/v1/openapi.json` và
`/v1/docs` không dùng envelope này.

| Field | Type/range | Source | Business meaning | Null/empty policy | Usage limit |
|---|---|---|---|---|---|
| `meta.as_of_date` | date | Recommendation snapshot | Ngày chốt dữ liệu phục vụ response. | Có thể là `null` khi snapshot chưa sẵn sàng. | Không dùng làm thời điểm request. |
| `meta.data_version` | string | Published dataset | Phiên bản dữ liệu nguồn của snapshot. | Có thể là `null` trên response lỗi chưa đọc được snapshot. | Đọc từ response, không hard-code. |
| `meta.rule_version` | string | Active recommendation ruleset | Phiên bản active recommendation ruleset của response. | Có thể là `null` trên response lỗi khi ruleset/snapshot chưa sẵn sàng. | Không nhầm với segmentation version. |
| `meta.request_id` | string | API runtime | Mã truy vết duy nhất của request. | Không null. | Gửi Team B khi báo lỗi; không suy ra business state. |
| `error.code` | enum | API runtime | Mã lỗi ổn định để client phân nhánh. | Chỉ có khi response lỗi. | Không phân nhánh theo `error.message`. |
| `error.message` | string | API runtime | Mô tả lỗi cho người đọc. | Chỉ có khi response lỗi. | Văn bản có thể thay đổi. |
| `error.request_id` | string | API runtime | Bản sao request ID của lỗi. | Chỉ có khi response lỗi; bằng `meta.request_id`. | Dùng để đối soát log. |
| `error.customer_id` | integer >= 1 | API runtime | Customer đã xác định được khi lỗi. | Có thể null hoặc vắng mặt nếu ID chưa hợp lệ. | Không dùng để suy ra customer tồn tại. |

Error code chỉ có `INVALID_CUSTOMER_ID`, `CUSTOMER_NOT_FOUND`, `DATA_NOT_READY` và
`INTERNAL_ERROR`. Trên response lỗi, `meta.as_of_date`, `meta.data_version` và
`meta.rule_version` có thể là `null`; đó không phải fallback.

## 3. Summary

`GET /v1/customer/{id}/summary` là tóm tắt cho AI Concierge: identity đã thu hẹp,
segment, score, hotel ưa thích và primary recommendation. `data.*` dưới đây chỉ
thuộc SummaryResponse.

| Field | Type/range | Source | Business meaning | Null/empty policy | Usage limit |
|---|---|---|---|---|---|
| `data.customer_id` | integer >= 1 | Customer Profile | Canonical customer identity. | Không null khi thành công. | Không ghép PII từ nguồn khác. |
| `data.display_name` | string | Customer Profile projection | Tên hiển thị không nhạy cảm. | Không null theo schema summary. | Không log hoặc dùng để định danh ngoài API. |
| `data.segment` | object | Customer Score Dataset | Nhóm primary segment đã publish. | Không null. | Không suy ra persona khác. |
| `data.segment.value` | enum segment | Segmentation output | Tên primary segment. | Không null. | Không dùng một mình để suy đoán excluded persona. |
| `data.segment.rule_id` | string | Segmentation output | Rule segmentation chọn segment. | Không null. | Không phải recommendation rule. |
| `data.segment.rule_version` | string | Segmentation rules | Phiên bản segmentation rule. | Không null. | Có thể khác `meta.rule_version`. |
| `data.segment.explanation` | string | Segmentation output | Lý do segment đã render. | Không null. | Không tính lại segment từ prose. |
| `data.score` | object | Customer Score Dataset | Bộ score RFM-only đã publish. | Không null. | Không dùng làm quyết định ngoài scope đã duyệt. |
| `data.score.customer_score` | integer 0..100 | Score formula | Score tổng chuẩn hóa. | Không null. | Không phải probability hay lifetime value. |
| `data.score.recency_score` | integer 1..5 | Score formula | Điểm recency. | Không null. | Không thay cho ngày booking. |
| `data.score.frequency_score` | integer 1..5 | Score formula | Điểm frequency. | Không null. | Không thay cho booking count. |
| `data.score.monetary_score` | integer 1..5 | Score formula | Điểm monetary. | Không null. | Không thay cho doanh thu USD. |
| `data.score.engagement_score` | integer or null | Score formula | Engagement chưa có input độc lập. | `engagement_score = null` trong v1. | Không tạo proxy hoặc tự điền điểm. |
| `data.score.score_basis` | `RFM_ONLY` | Score formula | Phạm vi score active. | Không null. | Không diễn giải là RFME. |
| `data.score.formula_version` | string | Score formula | Phiên bản công thức score. | Không null. | Không thay cho rule version. |
| `data.favorite_hotel` | object | Customer Feature Dataset | Hotel/location ưa thích đã publish. | Object không null. | Không suy ra sở thích luxury/family. |
| `data.favorite_hotel.hotel_id` | integer or null | Customer Feature Dataset | ID hotel được chọn theo rule canonical. | Null nếu không có hotel hợp lệ. | Không truy vấn thêm hotel từ response. |
| `data.favorite_hotel.location` | string or null | Customer Feature Dataset | Location của favorite hotel. | Null khi location không xác định. | Không dùng làm proxy persona. |
| `data.last_booking_date` | date or null | Customer Feature Dataset | Ngày booking hợp lệ gần nhất. | Null khi không có booking trong Booking Count Scope. | Không kết luận customer chưa từng đặt phòng. |
| `data.primary_recommendation` | object | Recommendation Dataset | Recommendation duy nhất hiển thị nhanh. | Không null khi summary thành công. | Không tạo recommendation thứ hai. |
| `data.primary_recommendation.code` | string | Recommendation ruleset | Recommendation code ổn định. | Không null. | Dùng code, không suy nghĩa từ title. |
| `data.primary_recommendation.title` | string | Recommendation ruleset | Tên offer hiển thị. | Không null. | Không phải bằng chứng nhu cầu thực tế. |
| `data.primary_recommendation.rule_id` | string | Recommendation ruleset | Rule recommendation match hoặc `SYSTEM_FALLBACK`. | Không null. | Không nhầm với segmentation rule. |
| `data.primary_recommendation.rule_version` | string | Active recommendation ruleset | Version rule tạo primary recommendation. | Không null. | Bằng `meta.rule_version`. |
| `data.primary_recommendation.explanation` | string | Recommendation Dataset | Lý do recommendation đã render. | Không null. | Không tự viết lại từ score/location. |

## 4. Insight

`GET /v1/customer/{id}/insight` trả profile tối thiểu, feature, segment và score.
Route này mở rộng cho consumer khác; Team C không bắt buộc tích hợp trong đợt đầu.

| Field | Type/range | Source | Business meaning | Null/empty policy | Usage limit |
|---|---|---|---|---|---|
| `data.customer_id` | integer >= 1 | Customer Profile | Canonical customer identity. | Không null. | Không ghép PII. |
| `data.profile` | object | Customer Profile projection | Profile thu hẹp cho insight. | Không null. | Không phải full profile. |
| `data.profile.customer_id` | integer >= 1 | Customer Profile | ID lặp để giữ profile self-contained. | Không null. | Phải khớp `data.customer_id`. |
| `data.profile.display_name` | string or null | Customer Profile projection | Tên hiển thị không nhạy cảm. | Có thể null. | Không log/tái nhận diện customer. |
| `data.features` | object | Customer Feature Dataset | Feature đã tính từ snapshot. | Không null. | Không tính lại từ raw API. |
| `data.features.booking_count` | integer >= 0 | Booking Count Scope | Số booking hợp lệ. | `0` hợp lệ. | `0` không đồng nghĩa New Customer. |
| `data.features.total_revenue` | decimal string | Paid Transaction Scope | Tổng paid revenue USD. | Không null. | Không thay cho booking count. |
| `data.features.avg_spending` | decimal string or null | Paid Transaction Scope | Chi tiêu trung bình theo scope canonical. | Null khi không có paid transaction hợp lệ. | Không thay null bằng `0`. |
| `data.features.last_booking_date` | date or null | Booking Count Scope | Ngày booking hợp lệ gần nhất. | Null khi không có booking hợp lệ. | Không suy lịch sử ngoài snapshot. |
| `data.features.days_since_last_booking` | integer >= 0 or null | Customer Feature Dataset | Khoảng ngày từ booking gần nhất tới as-of date. | Null khi không có booking hợp lệ. | Không tự đổi null thành zero. |
| `data.segment` | object | Customer Score Dataset | Primary segment đã publish. | Không null. | Xem cùng semantics Summary. |
| `data.segment.value` | enum segment | Segmentation output | Tên primary segment. | Không null. | Không suy diễn persona excluded. |
| `data.segment.rule_id` | string | Segmentation output | Rule segmentation đã chọn. | Không null. | Không phải recommendation rule. |
| `data.segment.rule_version` | string | Segmentation rules | Phiên bản segmentation rule. | Không null. | Có thể khác `meta.rule_version`. |
| `data.segment.explanation` | string | Segmentation output | Lý do segment đã render. | Không null. | Không tính lại segment từ prose. |
| `data.score` | object | Customer Score Dataset | Bộ score RFM-only. | Không null. | Xem cùng semantics Summary. |
| `data.score.customer_score` | integer 0..100 | Score formula | Score tổng chuẩn hóa. | Không null. | Không phải probability. |
| `data.score.recency_score` | integer 1..5 | Score formula | Điểm recency. | Không null. | Không thay cho ngày booking. |
| `data.score.frequency_score` | integer 1..5 | Score formula | Điểm frequency. | Không null. | Không thay cho booking count. |
| `data.score.monetary_score` | integer 1..5 | Score formula | Điểm monetary. | Không null. | Không thay cho revenue. |
| `data.score.engagement_score` | integer or null | Score formula | Engagement chưa active. | `engagement_score = null` trong v1. | Không tạo proxy. |
| `data.score.score_basis` | `RFM_ONLY` | Score formula | Tập component active. | Không null. | Không diễn giải là RFME. |
| `data.score.formula_version` | string | Score formula | Phiên bản công thức score. | Không null. | Không thay cho rule version. |
| `data.as_of_date` | date | Recommendation snapshot | As-of date lặp trong data. | Không null khi insight thành công. | Bằng `meta.as_of_date`. |
| `data.data_version` | string | Recommendation snapshot | Data version lặp trong data. | Không null khi insight thành công. | Bằng `meta.data_version`. |
| `data.rule_version` | string | Active recommendation ruleset | Ruleset version lặp trong data. | Không null khi insight thành công. | Bằng `meta.rule_version`; không phải segmentation version. |

## 5. Recommendation

`GET /v1/customer/{id}/recommendation` trả đúng một recommendation theo rank.
Fallback vẫn là output hợp lệ khi customer không match production rule.

| Field | Type/range | Source | Business meaning | Null/empty policy | Usage limit |
|---|---|---|---|---|---|
| `data.customer_id` | integer >= 1 | Customer Profile | Canonical customer identity. | Không null. | Không ghép PII. |
| `data.recommendations` | array, 1 item | Recommendation Dataset | Danh sách recommendation v1. | Không rỗng, tối đa một item. | Không thêm ranking client-side. |
| `data.recommendations[].rank` | integer, `1` | Recommendation ruleset | Thứ hạng recommendation. | Không null. | v1 chỉ có rank 1. |
| `data.recommendations[].code` | string | Recommendation ruleset | Recommendation code ổn định. | Không null. | Không suy nghĩa từ title. |
| `data.recommendations[].title` | string | Recommendation ruleset | Tên offer hiển thị. | Không null. | Không phải bằng chứng preference. |
| `data.recommendations[].rule_id` | string | Recommendation ruleset | Rule match hoặc `SYSTEM_FALLBACK`. | Không null. | Không nhầm với segmentation rule. |
| `data.recommendations[].rule_version` | string | Active recommendation ruleset | Version rule của item. | Không null khi thành công. | Bằng `meta.rule_version`. |
| `data.recommendations[].evidence` | object | Recommendation Dataset | Evidence của quyết định. | Không null. | Chỉ giải thích output đã publish. |
| `data.recommendations[].evidence.outcome` | `MATCHED` or `NO_ELIGIBLE_RULE_MATCHED` | Recommendation Dataset | Kết quả đánh giá recommendation rules. | Không null. | Fallback không phải rule match. |
| `data.recommendations[].evidence.segment` | string or null | Customer Score Dataset | Segment làm evidence. | Có thể null theo contract. | Không suy diễn persona khác. |
| `data.recommendations[].evidence.detail` | string | Recommendation Dataset | Diễn giải outcome kỹ thuật. | Không null. | Không thay explanation business. |
| `data.recommendations[].evidence.matched_conditions` | array | Rule evaluation trace | Các condition đã match. | `[]` cho fallback. | Không tự đánh giá lại condition. |
| `data.recommendations[].evidence.matched_conditions[].field` | string | Rule evaluation trace | Field rule đã kiểm tra. | Có item khi rule match. | Không thay field bằng proxy. |
| `data.recommendations[].evidence.matched_conditions[].operator` | `eq` | Rule evaluation trace | Operator đã áp dụng. | Có item khi rule match. | Chỉ mô tả ruleset active. |
| `data.recommendations[].evidence.matched_conditions[].expected` | string | Rule evaluation trace | Giá trị rule mong đợi. | Có item khi rule match. | Không phải customer value. |
| `data.recommendations[].evidence.matched_conditions[].actual` | string | Rule evaluation trace | Giá trị thực tế được so sánh. | Có item khi rule match. | Không dùng ngoài snapshot. |
| `data.recommendations[].evidence.missing_features` | array of string | Rule evaluation trace | Feature thiếu khiến rule không được đánh giá. | `[]` nếu không thiếu. | Không tự điền feature. |
| `data.recommendations[].explanation` | string | Recommendation Dataset | Lý do business đã render. | Không null. | Không tự soạn lại từ raw feature. |
| `data.as_of_date` | date | Recommendation snapshot | As-of date lặp trong data. | Không null khi thành công. | Bằng `meta.as_of_date`. |
| `data.data_version` | string | Recommendation snapshot | Data version lặp trong data. | Không null khi thành công. | Bằng `meta.data_version`. |
| `data.rule_version` | string | Active recommendation ruleset | Ruleset version lặp trong data. | Không null khi thành công. | Bằng `meta.rule_version`. |

## 6. Khái niệm xuyên endpoint

- **Persona:** trong v1, persona bằng primary segment cho mục đích business; nó
  không phải field trực tiếp của API và không được suy diễn cho persona excluded.
- **Segment:** phân loại primary đã publish, kèm segmentation rule/explanation.
- **Score:** RFM-only score gồm component và `customer_score`; không phải ML score.
- **Feature:** metric Sprint 1 đã publish, không được tính lại từ raw data endpoint.
- **Recommendation code:** mã offer ổn định; title là nhãn hiển thị.
- **Rank:** v1 chỉ có một recommendation nên luôn là `1`.
- **Evidence:** trace outcome, segment, condition và missing feature của rule.
- **Explanation:** câu business đã render từ output, khác với evidence kỹ thuật.
- **as-of date:** ngày chốt snapshot, không phải ngày client gọi API.
- **Version:** API version, data version, formula version và rule version có phạm vi
  riêng; consumer phải đọc từ response.

## 7. Version và invariant

Có đúng hai nghĩa nghiệp vụ của `rule_version`:

1. `segment.rule_version` là phiên bản segmentation rule, có thể khác recommendation ruleset.
2. `meta.rule_version`, `data.rule_version` và recommendation item-level
   `rule_version` là active recommendation ruleset của response.

`meta` là metadata canonical. Khi response chứa metadata lặp, `data.as_of_date`
bằng `meta.as_of_date`, `data.data_version` bằng `meta.data_version`, và
`data.rule_version` bằng `meta.rule_version`. Cả
`data.primary_recommendation.rule_version` và
`data.recommendations[].rule_version` bằng `meta.rule_version`.

Trong v1, `meta` là nguồn canonical và các giá trị metadata response-level lặp
trong `data` phải bằng `meta`. Xóa metadata response-level khỏi `data` là thay
đổi breaking và chỉ thực hiện trong `/v2` cùng migration note cho Team C.

`formula_version` chỉ version công thức score; `data_version` chỉ version snapshot
dữ liệu; API version là version contract `/v1`. Không so sánh hoặc thay thế các
namespace version này bằng nhau.

## 8. Null, fallback và lỗi

`engagement_score = null` là quyết định scope RFM-only, không phải missing data.
Feature recency (`last_booking_date`, `days_since_last_booking`) có thể null khi
customer không có booking hợp lệ. `favorite_hotel.hotel_id` và location cũng có
thể null mà không làm response lỗi.

`SYSTEM_FALLBACK` với `GENERAL_OFFER` và outcome
`NO_ELIGIBLE_RULE_MATCHED` là fallback là response thành công HTTP `200`; nó không
phải rule match và không che giấu lỗi cấu hình/snapshot. Lỗi API trả `data = null`
và error code phù hợp. Trên response lỗi, metadata snapshot có thể là `null`.

## 9. Cách dùng theo consumer

- **Marketing:** dùng segment, score, recommendation code/title và explanation để
  lập thông điệp; không suy diễn persona excluded hoặc nhu cầu luxury từ tên offer.
- **CRM:** dùng customer ID, as-of date, data version và rule version để đối soát
  campaign; không dùng response mock làm dữ liệu vận hành.
- **Team C:** tích hợp summary và recommendation trước, render rank/evidence/
  explanation, phân nhánh theo error code, và gửi request ID khi báo lỗi.

## 10. Ví dụ ngắn

**Matched:** customer VIP nhận `LUXURY_PACKAGE`, `rule_id = REC-VIP-001`,
`rank = 1`, evidence outcome `MATCHED`; tên offer không khẳng định customer có
sở thích luxury.

**Fallback mock:** fixture có thể mang `New Customer` khi lifecycle upstream đã
xác nhận, nhưng `New Customer` vẫn excluded khỏi recommendation production. Khi
không có rule eligible, response trả `SYSTEM_FALLBACK`, `GENERAL_OFFER` và
`NO_ELIGIBLE_RULE_MATCHED` với HTTP `200`.

## 11. Giới hạn v1

- Score chỉ RFM-only; không có Engagement proxy.
- API trả tối đa một recommendation với rank `1`.
- Không suy diễn Family, Business Traveler, Golf Lover hoặc New Customer production
  khi thiếu feature/gate được phê duyệt.
- Ví dụ OpenAPI/mock chỉ phục vụ contract, development và test; không dùng để ra
  quyết định kinh doanh ngoài contract.

## 12. Checklist nghiệm thu S3-DOC-03

- [x] Định nghĩa summary, insight, recommendation, persona, recommendation code,
  rank, evidence, explanation, segment, score, feature, as-of date và version.
- [x] Mọi field API có source, business meaning, null/empty policy và usage limit.
- [x] Marketing, CRM và Team C có hướng dẫn diễn giải chung.
- [x] Fallback, error và hai namespace `rule_version` được phân biệt rõ.
