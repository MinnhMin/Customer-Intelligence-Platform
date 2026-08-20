# S3-C360-01: Chiến lược Recommendation v1.0

| Trường | Giá trị |
|---|---|
| **Task** | `S3-C360-01` - Định nghĩa chiến lược recommendation rule-based có khả năng giải thích |
| **Owner** | Cao Đặng Quốc Vương |
| **Priority** | P0 |
| **Trạng thái** | `DONE` |
| **Phiên bản chiến lược** | `recommendation-strategy-v1.0` |
| **Mức độ hoàn thiện** | Bản v1.0 đã review và merge, là đầu vào cho `S3-C360-02` |
| **Bằng chứng review** | Đã review và merge vào `dev` (commit `9a38cfe`) |
| **Phụ thuộc** | Customer Profile, Customer Feature Dataset, Customer Segmentation và Customer Score Dataset của Sprint 2 |
| **Task tiếp theo** | `S3-C360-02`, `S3-INT-01` |

## 1. Mục tiêu và phạm vi

Sprint 2 đã xác định customer thuộc nhóm nào và có mức điểm ra sao. Sprint 3
dùng các kết quả đó để trả lời câu hỏi tiếp theo: nên đề xuất điều gì cho
customer và vì sao đề xuất đó phù hợp.

Chiến lược v1.0 quy định cách chọn một recommendation chính cho mỗi customer
đủ điều kiện. Recommendation được chọn từ primary segment đã phát hành ở
Sprint 2; hệ thống không tự tạo thêm segment và cũng không suy đoán sở thích
khi dữ liệu chưa có.

### 1.1. Nguyên tắc của phiên bản v1.0

- Dùng mô hình rule-based, tất định và có thể kiểm tra lại.
- Mỗi customer hợp lệ nhận tối đa một recommendation chính với `rank = 1`.
- Năm persona production được hỗ trợ trong v1 là `VIP`, `High Value`,
  `Churn Risk`, `Inactive` và `Potential`; các persona còn lại chỉ được dùng
  khi đã đóng đủ production gate tương ứng.
- `secondary_flags`, kể cả cờ `VIP`, chỉ là thông tin bổ sung. Cờ này không tạo
  persona thứ hai và không thay đổi primary segment.
- Customer bị reject hoặc quarantine không được sinh recommendation.
- Mọi recommendation phải truy vết được về segment, score/feature, snapshot,
  rule đã áp dụng và lý do nghiệp vụ.
- Không sử dụng Machine Learning, collaborative filtering, ranking model hoặc
  Engagement proxy trong phạm vi v1. Sprint 2 vẫn giữ
  `engagement_score = null`, `score_basis = "RFM_ONLY"`.

## 2. Nguồn dữ liệu và tính nhất quán snapshot

Recommendation chỉ sử dụng các artifact đã phát hành của Sprint 2 và các field
được định nghĩa trong contract Sprint 1. Dịch vụ không đọc trực tiếp database
của Team A và không tính lại các metric gốc.

| Nguồn | Field cần sử dụng | Vai trò |
|---|---|---|
| Customer Profile | `customer_id`, `created_at`, `favorite_hotel_id`, `favorite_location` và các thuộc tính profile được phê duyệt | Xác định customer, cung cấp ngữ cảnh profile và hỗ trợ kiểm tra vòng đời New Customer. |
| Customer Feature Dataset | `booking_count`, `last_booking_date`, `days_since_last_booking`, `total_revenue`, `avg_spending`, `as_of_date`, `data_version` | Cung cấp tín hiệu booking, recency và paid spending. |
| Customer Score Dataset | `segment`, segmentation `rule_id`, segmentation `rule_version`, `secondary_flags`, `recency_score`, `frequency_score`, `monetary_score`, `customer_score`, `engagement_score`, `score_basis`, `formula_version` | Xác định persona chính và cung cấp evidence RFM. |
| Metadata lần chạy | `source_run_id`, `run_id`, `as_of_date`, `data_version` | Đối soát nguồn dữ liệu và bảo đảm khả năng tái lập. |

Một recommendation chỉ hợp lệ khi các nguồn dữ liệu thuộc cùng customer
snapshot. `as_of_date` và `data_version` phải giống nhau giữa Feature Dataset,
Score Dataset, Recommendation Dataset, API và Dashboard. Output cũng phải lưu
phiên bản ruleset recommendation đang hoạt động.

Nếu phát hiện các nguồn thuộc khác snapshot, hệ thống không được ghép dữ liệu
để tạo recommendation. Đây là lỗi nhất quán dữ liệu, không phải trường hợp để
áp dụng fallback.

## 3. Persona được hỗ trợ

Trong tài liệu này, persona v1 chính là primary segment của Sprint 2. Cách làm
này giúp Recommendation Strategy dùng đúng contract đã được kiểm tra ở Sprint
2, thay vì tạo thêm một tầng phân loại chưa có dữ liệu và tiêu chí đánh giá.
Tuy nhiên, chỉ persona có feature definition đã được phê duyệt mới được đưa vào
`supported_personas` của production ruleset.

| Persona v1 | Segment nguồn | Mục tiêu đề xuất | Trạng thái production |
|---|---|---|---|
| `VIP` | `VIP` | Duy trì loyalty và khai thác giá trị cao của customer. | Đề xuất hỗ trợ trong ruleset v1. |
| `High Value` | `High Value` | Gợi ý nâng cấp cho customer có giá trị tốt nhưng chưa đạt VIP. | Đề xuất hỗ trợ trong ruleset v1. |
| `Churn Risk` | `Churn Risk` | Giữ chân customer trước khi chuyển sang Inactive. | Đề xuất hỗ trợ trong ruleset v1. |
| `Inactive` | `Inactive` | Kích hoạt lại customer đã lâu không quay lại. | Đề xuất hỗ trợ trong ruleset v1. |
| `Potential` | `Potential` | Nuôi dưỡng customer chưa có tín hiệu chuyên biệt. | Đề xuất hỗ trợ trong ruleset v1. |

Tập persona dùng làm đầu vào cho `S3-C360-02` được chốt như sau:

```yaml
supported_personas:
  - "VIP"
  - "High Value"
  - "Churn Risk"
  - "Inactive"
  - "Potential"
excluded_personas:
  - "New Customer"
  - "Family"
  - "Business Traveler"
  - "Golf Lover"
```

`New Customer` nằm trong `excluded_personas` cho tới khi đóng production gate.
Rule `REC-NEW-001` chỉ được activate production sau khi Team A xác nhận
`created_at` là thời điểm tạo profile canonical, timezone được chuẩn hóa theo
`UTC+07:00` và semantics vòng đời đủ để phân biệt customer mới với customer cũ
không có booking trong snapshot. Trước khi có xác nhận đó, kết quả New Customer
chỉ dùng cho review hoặc fixture, không được coi là production output.

## 4. Persona bị loại trừ trong v1

Các persona dưới đây chưa được đưa vào `supported_personas` vì feature definition
hoặc điều kiện production gate chưa hoàn tất. Production rule không được tham
chiếu persona bị loại trừ.

| Persona | Offer dự kiến | Feature còn thiếu | Điều kiện để xem xét hỗ trợ |
|---|---|---|---|
| `New Customer` | `WELCOME_PROMOTION` - Welcome Promotion | Semantics `created_at` canonical, timezone `UTC+07:00`, lịch sử booking và paid transaction đủ để xác định vòng đời customer | Team A phải xác nhận semantics profile/lifecycle, timezone và null policy trước khi activate rule. |
| `Family` | `FAMILY_COMBO` - Family Combo | `party_size`, `child_count` hoặc `family_room_signal` | Phải có nguồn field, cách tổng hợp theo customer, kiểu dữ liệu, null policy và quality checks được phê duyệt. |
| `Business Traveler` | `BUSINESS_PACKAGE` - Business Package | `trip_purpose`, `corporate_account_id` hoặc `company_booking_signal` | Phải chốt ngữ nghĩa nguồn, cách tổng hợp, kiểu dữ liệu, null policy và quality checks. |
| `Golf Lover` | `GOLF_PACKAGE` - Golf Package | Chưa có feature về sở thích hoặc hoạt động golf | Phải có nguồn từ Team A, công thức feature, kiểu dữ liệu, null policy và quality checks. |

Các offer trong bảng chỉ là hướng phát triển hoặc draft có điều kiện, chưa phải
output production của v1. Chúng không được xuất hiện trong Recommendation
Dataset hoặc API production trước khi persona tương ứng được chuyển vào
`supported_personas`.

Không được dùng `gender`, `nationality`, `favorite_location`,
`favorite_hotel_id` hoặc hạng sao khách sạn làm proxy cho Family,
Business Traveler hay Golf Lover. Nếu feature cần thiết bị thiếu, hệ thống phải
ghi nhận thiếu feature, không được tự điền hoặc suy diễn giá trị.

## 5. Ma trận persona-to-offer

Ma trận dưới đây là danh sách rule production dự kiến cho v1. Điều kiện của
mỗi rule dựa trên segment đã được Sprint 2 công bố. Các score và feature trong
cột evidence dùng để giải thích kết quả, không dùng để tính lại segment.

Các rule trong ma trận chỉ trở thành production output sau khi hoàn thành
review, kiểm thử và quy trình phát hành.

| Priority | Rule ID | Persona / segment | Điều kiện | Recommendation code | Recommendation title | Evidence bắt buộc |
|---:|---|---|---|---|---|---|
| 600 | `REC-CHURN-001` | `Churn Risk` | `segment = "Churn Risk"` | `WIN_BACK_OFFER` | Win-back Offer | `segment`, segmentation rule metadata, `days_since_last_booking`, `last_booking_date`, RFM scores, `customer_score`, `as_of_date`. |
| 500 | `REC-VIP-001` | `VIP` | `segment = "VIP"` | `LUXURY_PACKAGE` | Luxury Resort Package | `segment`, segmentation rule metadata, RFM component scores, `customer_score`, `secondary_flags`, `as_of_date`. |
| 400 | `REC-HIGH-VALUE-001` | `High Value` | `segment = "High Value"` | `PREMIUM_UPGRADE` | Premium Stay Upgrade | `segment`, segmentation rule metadata, RFM component scores, `customer_score`, `avg_spending` nếu có, `as_of_date`. |
| 200 | `REC-INACTIVE-001` | `Inactive` | `segment = "Inactive"` | `REACTIVATION_OFFER` | Reactivation Offer | `segment`, segmentation rule metadata, `days_since_last_booking`, `last_booking_date`, RFM scores, `customer_score`, `as_of_date`. |
| 100 | `REC-POTENTIAL-001` | `Potential` | `segment = "Potential"` | `DISCOVERY_OFFER` | Discovery Offer | `segment`, segmentation rule metadata, RFM scores hiện có, `customer_score`, feature evidence hiện có, `as_of_date`. |

### 5.1. Rule draft có điều kiện: New Customer

`REC-NEW-001` không thuộc ma trận production ở trên. Đây là draft để chuẩn bị
cho trường hợp Team A đóng production gate của New Customer.

| Trường | Giá trị draft |
|---|---|
| `rule_id` | `REC-NEW-001` |
| `priority` | `300` khi được activate sau này |
| `persona` | `New Customer` |
| Điều kiện dự kiến | `segment = "New Customer"` |
| `recommendation.code` | `WELCOME_PROMOTION` |
| `recommendation.title` | `Welcome Promotion` |
| Trạng thái | Conditional draft, chưa activate production |

Draft này chỉ được chuyển vào production ruleset sau khi `New Customer` được
chuyển từ `excluded_personas` sang `supported_personas` và có bằng chứng Team A
đã xác nhận lifecycle/timezone.

### 5.2. Lý do nghiệp vụ và explanation

Explanation phải giúp người dùng hiểu hai điều: recommendation nào được chọn
và dữ liệu nào dẫn đến quyết định đó. Không được chỉ trả về tên package hoặc
một câu chung chung không có evidence.

| Rule ID | Lý do nghiệp vụ | Template explanation |
|---|---|---|
| `REC-CHURN-001` | Ưu tiên kéo customer quay lại trước khi rơi vào trạng thái Inactive. | `Gợi ý {recommendation.title} vì customer thuộc Churn Risk; booking hợp lệ gần nhất cách as_of_date {days_since_last_booking} ngày.` |
| `REC-VIP-001` | Duy trì nhóm customer có tín hiệu giá trị và loyalty cao nhất theo rule đã duyệt. | `Gợi ý {recommendation.title} vì customer thuộc VIP, có customer_score = {customer_score} và RFM evidence {recency_score}/{frequency_score}/{monetary_score}.` |
| `REC-HIGH-VALUE-001` | Tạo cơ hội upsell cho customer có giá trị tốt nhưng chưa đủ điều kiện VIP. | `Gợi ý {recommendation.title} vì customer thuộc High Value với customer_score = {customer_score}; segment chưa đạt điều kiện VIP.` |
| `REC-NEW-001` | Khuyến khích customer mới hoàn tất booking đầu tiên. | `Gợi ý {recommendation.title} vì profile mới {profile_age_days} ngày, booking_count = 0 và chưa có paid transaction hợp lệ.` |
| `REC-INACTIVE-001` | Kích hoạt lại customer đã không có booking hợp lệ trong thời gian dài. | `Gợi ý {recommendation.title} vì customer thuộc Inactive; booking hợp lệ gần nhất cách as_of_date {days_since_last_booking} ngày.` |
| `REC-POTENTIAL-001` | Nuôi dưỡng customer hợp lệ nhưng chưa khớp một nhóm giá trị hoặc vòng đời cụ thể hơn. | `Gợi ý {recommendation.title} vì customer hợp lệ thuộc Potential nhưng chưa khớp nhóm ưu tiên chuyên biệt.` |

Các giá trị trong template phải lấy từ đúng snapshot đang được xử lý. Template
không được khẳng định customer có nhu cầu Family, Business, Golf hoặc luxury
nếu không có feature được duyệt làm bằng chứng. `LUXURY_PACKAGE` là tên offer
dành cho nhóm VIP, không phải kết luận rằng customer đã thể hiện sở thích
luxury.

## 6. Thứ tự ưu tiên và cách đánh giá

Các rule production được sắp theo thứ tự sau:

```text
REC-CHURN-001
  -> REC-VIP-001
  -> REC-HIGH-VALUE-001
  -> REC-INACTIVE-001
  -> REC-POTENTIAL-001
```

Quy tắc sắp xếp chính thức là `priority DESC`, sau đó `rule_id ASC` để phá hòa.
Ý nghĩa nghiệp vụ của thứ tự hiện tại là ưu tiên xử lý nguy cơ rời bỏ trước,
sau đó mới đến giá trị customer, onboarding và nuôi dưỡng tổng quát.

Nếu Team A đóng gate của New Customer, `REC-NEW-001` sẽ được đưa vào giữa
`REC-HIGH-VALUE-001` và `REC-INACTIVE-001` với priority `300`.

Trong phiên bản hiện tại, mỗi customer hợp lệ đã có đúng một primary segment
nên các rule thường không chồng lấp. Việc chốt priority vẫn cần thiết để kết
quả không thay đổi khi thêm điều kiện hợp lệ hoặc mở rộng rule ở các phiên bản
sau.

Khi đánh giá một customer, Rule Processor phải thực hiện theo trình tự:

1. Bỏ qua customer đã bị Sprint 2 reject hoặc quarantine.
2. Kiểm tra score, segment và feature artifact thuộc cùng snapshot.
3. Chỉ xét các rule đã được bật và thuộc ruleset hợp lệ đang hoạt động.
4. Đánh giá rule theo priority, chọn match đủ điều kiện đầu tiên và trả về
   recommendation với `rank = 1`.
5. Giữ `secondary_flags` trong evidence, nhưng không dùng cờ này để tạo thêm
   recommendation hoặc ghi đè primary segment.
6. Nếu rule cần một feature đang thiếu, đánh dấu
   `NOT_EVALUATED_MISSING_FEATURE`, ghi tên feature thiếu và chuyển sang rule kế
   tiếp. Feature thiếu không bao giờ được coi là điều kiện đúng.

Với cùng snapshot và cùng ruleset đang hoạt động, rule được chọn,
recommendation, thứ tự và explanation phải giống nhau qua các lần chạy lại.

## 7. Hợp đồng đầu ra

Mỗi recommendation không phải fallback phải có tối thiểu các field sau:

| Field | Yêu cầu |
|---|---|
| `customer_id` | Định danh customer dương, lấy từ source snapshot. |
| `recommendation_code` | Mã offer ổn định, lấy từ ma trận. |
| `recommendation_title` | Tên offer hiển thị cho người dùng. |
| `rank` | `1` trong v1 vì chỉ có một recommendation chính. |
| `persona` | Persona được hỗ trợ, bằng primary segment của Sprint 2. |
| `rule_id` | Rule đã match trong ma trận. |
| `rule_version` | Phiên bản ruleset recommendation đang hoạt động. |
| `evidence` | Giá trị segment, score, feature và metadata thực tế dùng để giải thích. |
| `explanation` | Câu giải thích đã render, nêu lý do chọn recommendation. |
| `as_of_date` | Ngày chốt của snapshot. |
| `data_version` | Phiên bản dữ liệu hoặc contract nguồn. |

Trong `evidence` cũng nên giữ `formula_version` và segmentation `rule_version`
để có thể lần ngược recommendation về output của Sprint 2.

## 8. Fallback tất định

Fallback được dùng khi không có rule recommendation đang bật nào đủ điều kiện
match customer. Đây là phương án an toàn cho customer hợp lệ chưa khớp rule,
không phải cách che giấu lỗi cấu hình.

| Field | Giá trị cố định |
|---|---|
| `rule_id` | `SYSTEM_FALLBACK` |
| `rule_version` | `version` của ruleset đang hoạt động |
| `rank` | `1` |
| `recommendation_code` | `GENERAL_OFFER` |
| `recommendation_title` | `Ưu đãi phổ thông` |
| `evidence.outcome` | `NO_ELIGIBLE_RULE_MATCHED` |
| `evidence.detail` | `Không có rule đủ điều kiện nào khớp customer.` |
| `explanation` | `Áp dụng Ưu đãi phổ thông vì không có rule đủ điều kiện nào khớp customer.` |

Khi cấu hình malformed, trùng `rule_id`, dùng operator không hỗ trợ hoặc vi phạm
contract, cấu hình phải bị từ chối trước khi activate. Hệ thống giữ ruleset hợp
lệ gần nhất và ghi validation error. Không được trả kết quả thành công từ
cấu hình lỗi.

Nếu service hoặc dữ liệu bị lỗi đến mức không thể tạo một kết quả hợp lệ, hệ
thống phải trả API error theo contract tương ứng, không dùng fallback để che
giấu lỗi vận hành.

## 9. Ví dụ áp dụng

### 9.1. Customer VIP

```json
{
  "customer_id": 1001,
  "segment": "VIP",
  "customer_score": 83,
  "recency_score": 5,
  "frequency_score": 4,
  "monetary_score": 4,
  "as_of_date": "2026-07-23"
}
```

Kết quả: chọn `REC-VIP-001`, trả `LUXURY_PACKAGE`, `rank = 1`. Explanation
phải kèm customer score, ba component RFM và rule segmentation VIP.

### 9.2. Customer Churn Risk có cờ VIP

```json
{
  "customer_id": 1004,
  "segment": "Churn Risk",
  "secondary_flags": ["VIP"],
  "days_since_last_booking": 200,
  "customer_score": 76,
  "as_of_date": "2026-07-23"
}
```

Kết quả: chọn `REC-CHURN-001`, trả `WIN_BACK_OFFER`. Cờ VIP được giữ trong
evidence nhưng không ghi đè primary segment Churn Risk.

### 9.3. Customer mới - draft conditional

```json
{
  "customer_id": 1002,
  "segment": "New Customer",
  "booking_count": 0,
  "avg_spending": null,
  "profile_age_days": 10,
  "as_of_date": "2026-07-23"
}
```

Kết quả draft dự kiến: chọn `REC-NEW-001`, trả `WELCOME_PROMOTION` sau khi
production gate được đóng. Hiện tại đây chỉ là fixture/review output, không phải
recommendation production. `booking_count = 0` không đủ để tự kết luận New
Customer; hệ thống còn phải dựa vào semantics của profile và paid transaction đã
được phê duyệt.

### 9.4. Customer Potential

Customer hợp lệ có primary segment `Potential` nhận `REC-POTENTIAL-001` và
`DISCOVERY_OFFER`. Explanation phải nói rõ customer không khớp nhóm chuyên biệt
nào, không được tự gán thêm persona.

## 10. Versioning và khả năng tái lập

- Thay đổi phạm vi persona, ánh xạ offer, ý nghĩa priority, fallback hoặc
  explanation contract phải tạo phiên bản chiến lược mới.
- Thay đổi điều kiện, priority, recommendation hoặc explanation template của
  rule đang hoạt động phải tăng phiên bản ruleset.
- Không sửa output lịch sử khi phát hành phiên bản chiến lược hoặc ruleset mới.
- Ruleset mới phải được kiểm tra trước khi activate. Nếu không hợp lệ, giữ
  phiên bản hợp lệ gần nhất.
- Cùng `source_run_id`, `as_of_date`, `data_version` và ruleset version phải
  tạo cùng recommendation, thứ tự và checksum.

## 11. Checklist nghiệm thu `S3-C360-01`

- [x] Đã chốt mục tiêu, phạm vi, đầu vào, đầu ra, snapshot và as-of date.
- [x] Năm persona đủ điều kiện production có ánh xạ offer và lý do nghiệp vụ.
- [x] `New Customer` có draft `WELCOME_PROMOTION` nhưng chưa nằm trong ma trận
      production vì lifecycle/timezone gate của Team A chưa đóng.
- [x] Đã chốt priority và quy tắc phá hòa tất định.
- [x] Đã định nghĩa fallback gồm `SYSTEM_FALLBACK`,
      `NO_ELIGIBLE_RULE_MATCHED`, active `rule_version`, recommendation code/title
      và explanation đã render.
- [x] Mọi recommendation có thể truy vết về segment, score/feature evidence và
      lý do nghiệp vụ.
- [x] `New Customer`, `Family`, `Business Traveler` và `Golf Lover` được đưa vào danh
      sách loại trừ vì chưa có feature definition được phê duyệt.
- [x] Feature thiếu không được suy diễn hoặc coi là điều kiện đúng.
- [x] `New Customer` được đánh dấu conditional và chưa activate production khi
      chưa có xác nhận lifecycle/timezone của Team A.
- [x] Engagement, Machine Learning và các bonus của Sprint 3 chưa được đưa vào
      phạm vi v1.

## Tài liệu tham chiếu

- [Backlog Sprint 3](../../../BACKLOG/SPRINT_3_RECOMMENDATION_API.md)
- [Segmentation Rule Definition Sprint 2](../../sprint2/vuong020304/segmentation_rule_definition.md)
- [Segmentation Framework Sprint 2](../../sprint2/vuong020304/segmentation_framework.md)
- [Customer Persona Experiment Sprint 2](../../sprint2/vuong020304/customer_persona_experiment.md)
- [Score Formula Sprint 2](../../sprint2/minh/score_formula.md)
- [Customer Feature Dataset Contract Sprint 1](../../sprint1/minh/feature_dataset_contract.md)
