# S2-DOC-02: Segmentation Rule Definition

| Field | Value |
|---|---|
| **Task** | `S2-DOC-02` — Rule Definition cho Customer Segmentation |
| **Owner** | Cao Đặng Quốc Vương |
| **Priority** | P0 |
| **Task status** | `DONE` |
| **Rule maturity** | `APPROVED DRAFT` |
| **Reviewers** | Nguyễn Tuấn Minh (nhất quán API/Dashboard); Nguyễn Khánh Toàn (input/output và tái lập) |
| **Depends on** | `S2-C360-02` rule-definition approval; [`S2-C360-04`](segmentation_scenario_validation.md) |
| **Draft config** | [`segmentation_rules_draft.yaml`](segmentation_rules_draft.yaml) |
| **Rule version** | `s2-segmentation-draft-v1` |
| **Evidence** | [`S2-C360-04 scenario validation`](segmentation_scenario_validation.md) |

> **Phạm vi phê duyệt:** Lead đã duyệt threshold của sáu segment cho bản draft,
> chỉ dùng USD và contract `secondary_flags`. Đây là approved draft để làm đầu
> vào cho `S2-C360-03`. Đây là Rule Definition đã khớp implementation Sprint 2;
> xác nhận profile lifecycle/timezone Team A và sensitivity analysis là điều kiện
> riêng trước khi kích hoạt production rule.

## 1. Nguyên tắc chung

### 1.1. Eligibility

Chỉ đánh segment cho row đạt điều kiện của `S2-C360-01` và pre-validation:

```text
accepted Customer Profile
AND exactly one Feature Dataset row per (customer_id, as_of_date)
AND same run_id / as_of_date / data_version
AND no blocking Data Quality or pre-validation issue
```

Row bị reject/quarantine không được gán segment để làm đẹp phân bố. Row hợp lệ
không khớp rule cụ thể sẽ dùng `Potential` fallback.

### 1.2. Field sources

| Rule input | Nguồn canonical | Ghi chú |
|---|---|---|
| `booking_count`, `last_booking_date`, `days_since_last_booking`, `total_revenue`, `avg_spending` | Customer Feature Dataset | Phải vượt qua S2-DATA-01 pre-validation. |
| RFM scores và `rfm_sum` | Customer Feature Dataset qua `sprint2-score-rfm-v1` | Dùng Recency, Frequency, Monetary; không có Engagement proxy. |
| `created_at` | Customer Profile | Chuẩn hóa về `UTC+07:00` trước khi tính `profile_age_days`. |
| `as_of_date`, `data_version` | Customer Feature Dataset | Cùng snapshot cho segmentation và scoring. |

### 1.3. Common derived fields

```text
has_valid_booking
  = booking_count > 0 AND last_booking_date IS NOT NULL

recency_days
  = days_since_last_booking

profile_age_days
  = as_of_date - DATE(created_at normalized to UTC+07:00)

no_valid_paid_transaction
  = avg_spending IS NULL
```

`booking_count` và `last_booking_date` dùng **Booking Count Scope** của Sprint
1: `status IN {confirmed, completed}` và `booking_date <= as_of_date`, sau khi
đã loại/quarantine record không hợp lệ và deduplicate theo `booking.id`.

`total_revenue` không thay thế `booking_count`: nó dùng **Paid Transaction Scope**
riêng, chỉ gồm paid USD transaction hợp lệ trước cutoff. Vì hai scope độc lập,
`booking_count = 0` nhưng `total_revenue > 0` là trạng thái hợp lệ có thể xảy ra.

Không dùng riêng chuỗi `total_revenue` để suy ra có transaction hay không: giá trị
`"0"` có thể là default khi không có transaction hoặc là tổng của transaction hợp
lệ amount bằng zero tùy cách giữ scale đầu vào. `avg_spending IS NULL` mới là tín
hiệu canonical cho không có booking nào có Transaction paid hợp lệ; transaction
paid hợp lệ amount bằng zero sẽ cho `avg_spending = 0` thay vì `NULL`.

### 1.4. Missing data

- Row có blocking issue từ pre-validation bị reject/quarantine và không gán segment.
- `booking_count = 0` cùng `last_booking_date = NULL` là trạng thái hợp lệ, không
  tự động coi là thiếu dữ liệu.
- Nếu field bắt buộc của Churn Risk/Inactive bị thiếu hoặc invalid, rule không
  match; nếu lỗi là blocking thì row phải được quarantine trước segmentation.
- Nếu bất kỳ RFM field nào của VIP/High Value bị thiếu hoặc invalid, rule không
  match; không được tự điền score mặc định.
- Nếu `created_at`, timezone cần thiết để tính profile age hoặc total revenue bị
  thiếu/invalid, New Customer không được đánh giá; row hợp lệ còn lại chỉ có thể
  đi tiếp đến rule khác hoặc Potential fallback.
- `created_at > as_of_date` là blocking Data Quality issue và phải được
  reject/quarantine, không được chuyển thành Potential.

### 1.5. Precedence

Rule được xét theo thứ tự đã chốt ở `S2-C360-01`:

```text
Churn Risk -> VIP -> High Value -> New Customer -> Inactive -> Potential fallback
```

Customer có thể đồng thời thỏa nhiều điều kiện. Chỉ rule đầu tiên được output.
Riêng `secondary_flags` được đánh giá độc lập để giữ tín hiệu quan trọng như
VIP khi primary segment bị chọn bởi rule có precedence cao hơn.

## 2. Rule summary

| Precedence | Rule ID | Segment | Điều kiện draft | Trạng thái |
|---:|---|---|---|---|
| 1 | `SEG_CHURN_RISK` | `Churn Risk` | `has_valid_booking AND 181 <= recency_days <= 365` | Chốt cho draft |
| 2 | `SEG_VIP` | `VIP` | `rfm_sum >= 10 AND m_score >= 3 AND frequency_cnt >= 5 AND recency_days <= 180` | Approved draft |
| 3 | `SEG_HIGH_VALUE` | `High Value` | `7 <= rfm_sum <= 9 AND m_score >= 3 AND recency_days <= 180` | Approved draft |
| 4 | `SEG_NEW_CUSTOMER` | `New Customer` | `0 <= profile_age_days <= 30 AND booking_count = 0 AND no_valid_paid_transaction` | Approved draft |
| 5 | `SEG_INACTIVE` | `Inactive` | `has_valid_booking AND recency_days > 365` | Chốt cho draft |
| 6 | `SEG_POTENTIAL_FALLBACK` | `Potential` | Customer hợp lệ nhưng không khớp rule 1-5 | Fallback bắt buộc |

Mọi điều kiện trong bảng là điều kiện **AND**. Precedence giải quyết trường hợp
điều kiện giữa các rule chồng lấp.

## 3. Chi tiết từng rule

### 3.1. `SEG_CHURN_RISK` — Churn Risk

**Mục tiêu:** ưu tiên giữ chân customer đã từng đặt phòng nhưng đã lâu không
quay lại và có nguy cơ rời bỏ.

**Điều kiện draft:**

```text
has_valid_booking
AND 181 <= days_since_last_booking <= 365
```

**Boundary:**

- `180` ngày chưa vào Churn Risk theo mốc draft này.
- `181` ngày bắt đầu Churn Risk.
- `365` ngày cuối cùng của Churn Risk.
- `366` ngày trở lên chuyển sang `Inactive`, nếu không khớp rule có precedence cao hơn.
- Customer chưa có booking hợp lệ không vào Churn Risk.

**Explanation template:**

```text
Customer có booking hợp lệ gần nhất cách as_of_date {recency_days} ngày
thuộc khoảng Churn Risk [181..365].
```

**Ví dụ đạt:** `booking_count=2`, `last_booking_date` cách `as_of_date` 200
ngày -> `Churn Risk`.

**Ví dụ không đạt:** `booking_count=0`, `total_revenue="120.00"` -> không đủ
điều kiện; không suy diễn Churn Risk từ doanh thu riêng lẻ.

### 3.2. `SEG_VIP` — VIP

**Mục tiêu:** nhận diện customer có giá trị và mức độ tương tác cao để ưu tiên
chăm sóc. Nếu đồng thời Churn Risk, precedence vẫn trả `Churn Risk` để không
bỏ qua cảnh báo rời bỏ.

**Điều kiện approved draft:**

```text
rfm_sum >= 10
AND m_score >= 3
AND frequency_cnt >= 5
AND recency_days <= 180
```

**Lý do chọn input:** `rfm_sum` kết hợp Recency/Frequency/Monetary; `m_score`
giữ sàn giá trị; `frequency_cnt` bảo đảm VIP không chỉ dựa vào một giao dịch;
`recency_days` bảo đảm customer còn tương tác gần đây.

**Điều kiện trước production:** RFM hiện là experimental trên fixture nhỏ;
`m_score` của fixture hiện chỉ đạt 1..3 và Sprint 1 chỉ nhận USD. Không dùng ví dụ
`total_revenue >= 100 triệu` trong Sprint Book trực tiếp với dataset hiện tại vì
đơn vị/nguồn currency chưa tương thích và chưa có dữ liệu production để hiệu chỉnh.

**Explanation template:**

```text
Customer đạt RFM sum {rfm_sum} (>=10), M score {m_score} (>=3),
frequency {frequency_cnt} (>=5) và recency {recency_days} ngày (<=180);
đủ điều kiện VIP theo {rule_version}.
```

**Ví dụ đạt:** `rfm_sum=11`, `m_score=3`, `frequency_cnt=5`,
`recency_days=30` -> `VIP` nếu không khớp Churn Risk.

**Ví dụ không đạt:** `rfm_sum=11` nhưng `m_score=2` -> không đạt sàn Monetary;
không tự gán VIP chỉ vì tổng điểm cao.

### 3.3. `SEG_HIGH_VALUE` — High Value

**Mục tiêu:** nhận diện customer có giá trị tốt nhưng chưa đạt VIP.

**Điều kiện approved draft:**

```text
7 <= rfm_sum <= 9
AND m_score >= 3
AND recency_days <= 180
```

Rule `VIP` được xét trước. Vì vậy customer có `rfm_sum >= 10` không ra High
Value dù các điều kiện khác của High Value cùng đúng.

**Điều kiện trước production:** dải `7..9` kế thừa dải Silver experimental của
Sprint 1; cần chạy sensitivity trên dữ liệu Team A thật trước khi phát hành rule
production.

**Explanation template:**

```text
Customer đạt RFM sum {rfm_sum} ([7..9]), M score {m_score} (>=3) và
recency {recency_days} ngày (<=180); chưa đạt điều kiện VIP nên thuộc
High Value theo {rule_version}.
```

**Ví dụ đạt:** `rfm_sum=9`, `m_score=3`, `recency_days=60` -> `High Value`.

**Ví dụ không đạt:** `rfm_sum=8`, `m_score=2` -> không đạt điều kiện giá trị;
chuyển xuống rule tiếp theo hoặc fallback.

### 3.4. `SEG_NEW_CUSTOMER` — New Customer

**Mục tiêu:** nhận diện customer mới để thiết kế onboarding phù hợp, không nhầm
với customer cũ nhưng không có booking trong snapshot hiện tại.

**Điều kiện approved draft:**

```text
0 <= profile_age_days <= 30
AND booking_count = 0
AND no_valid_paid_transaction
```

**Không được dùng `booking_count = 0` đơn độc.** Sprint 1 đã chốt rằng
`booking_count = 0` không đồng nghĩa Customer chưa từng đặt phòng, vì Paid
Transaction Scope độc lập với Booking Count Scope.

**Điều kiện trước production:** xác nhận `created_at` là thời điểm tạo profile
canonical và timezone của timestamp trước khi tính age. Nếu profile có
`created_at > as_of_date`, đó là dữ liệu invalid, không phải New Customer. Nếu
không có lịch sử booking trước snapshot hoặc profile creation semantics chưa rõ,
rule này không được activate cho production.

**Missing data:** `created_at` null/invalid, timezone chưa xác định hoặc
`avg_spending` không xác định -> không đánh giá rule này; tiếp tục
precedence/fallback, không tự điền giá trị.

**Explanation template:**

```text
Profile được tạo {profile_age_days} ngày ([0..30]) trước as_of_date,
booking_count=0 và avg_spending=null; chưa có booking trong Booking Count Scope
và chưa có paid transaction hợp lệ.
```

**Ví dụ đạt:** profile age 10 ngày, `booking_count=0`,
`total_revenue="0"`, `avg_spending=NULL` -> `New Customer` nếu không khớp rule
cao hơn.

**Ví dụ không đạt:** `booking_count=0`, `total_revenue="0.00"` hoặc
`total_revenue="0"`, `avg_spending="0.00"` -> không đạt New Customer theo rule
này; không kết luận customer chưa từng đặt phòng. `total_revenue="120.00"` cũng
không đạt.

### 3.5. `SEG_INACTIVE` — Inactive

**Mục tiêu:** nhận diện customer đã từng có booking hợp lệ nhưng không quay lại
trong thời gian dài để phục hồi.

**Điều kiện draft:**

```text
has_valid_booking
AND days_since_last_booking > 365
```

**Boundary:** `365` ngày vẫn thuộc vùng trước đó; `366` ngày bắt đầu Inactive.
Churn Risk được xét trước nên không có vùng chồng lấp với Inactive theo mốc
draft này.

**Explanation template:**

```text
Customer có booking hợp lệ gần nhất cách as_of_date {recency_days} ngày,
vượt ngưỡng Inactive >365 ngày.
```

**Ví dụ đạt:** `booking_count=3`, `days_since_last_booking=403` -> `Inactive`.

**Ví dụ không đạt:** `booking_count=0`, `last_booking_date=null` -> không vào
Inactive; customer hợp lệ sẽ tiếp tục đến New Customer hoặc Potential tùy rule.

### 3.6. `SEG_POTENTIAL_FALLBACK` — Potential

**Mục tiêu:** bảo đảm customer hợp lệ luôn có một segment khi không khớp rule
chuyên biệt nào.

**Điều kiện:**

```text
eligible_customer
AND NOT matched(SEG_CHURN_RISK, SEG_VIP, SEG_HIGH_VALUE, SEG_NEW_CUSTOMER, SEG_INACTIVE)
```

**Output cố định:**

```text
segment = Potential
rule_id = SEG_POTENTIAL_FALLBACK
```

Potential không được dùng để chứa customer bị quarantine, thiếu feature bắt
buộc hoặc có Data Quality blocking issue.

**Explanation template:**

```text
Customer hợp lệ không khớp rule chuyên biệt nào; áp dụng Potential fallback.
```

## 4. Boundary và precedence examples

| Tình huống | Kết quả |
|---|---|
| `recency_days=181`, có booking hợp lệ | `Churn Risk` |
| `recency_days=365`, có booking hợp lệ | `Churn Risk` |
| `recency_days=366`, có booking hợp lệ | `Inactive` |
| Khớp Churn Risk và VIP | `Churn Risk` theo precedence |
| Khớp VIP và High Value | `VIP` theo precedence |
| Khớp High Value và New Customer | `High Value` theo precedence |
| Khớp New Customer và Inactive | `New Customer` theo precedence |
| Không khớp rule chuyên biệt nhưng row hợp lệ | `Potential` fallback |
| Bị quarantine hoặc feature bắt buộc bị thiếu | Reject/quarantine, không gán segment |

## 5. Mapping quyết định kinh doanh

| Quyết định | Segment/rule hỗ trợ | Cách dùng |
|---|---|---|
| VIP identification | `SEG_VIP`, VIP secondary flag | Ưu tiên chính sách chăm sóc cho customer giá trị cao. |
| Churn risk | `SEG_CHURN_RISK` | Ưu tiên chiến dịch win-back trước khi customer trở thành Inactive. |
| Upsell | `SEG_HIGH_VALUE`, `SEG_POTENTIAL_FALLBACK` | Nuôi dưỡng hoặc upsell customer chưa đạt VIP. |
| Voucher targeting | `SEG_NEW_CUSTOMER`, `SEG_INACTIVE` | Gửi onboarding hoặc reactivation theo lifecycle. |

## 6. Scenario evidence

[`segmentation_scenario_validation.md`](segmentation_scenario_validation.md)
ghi tám kịch bản S2-C360-04: sáu segment đại diện, một xung đột precedence
Churn Risk/VIP, và một fallback phân biệt `booking_count=0` với New Customer.
Mỗi kịch bản đối chiếu input feature/profile, RFM, rule/threshold, output runtime
và quyết định business.

## 7. Externalized threshold và secondary flags

Các threshold draft được lưu tại
[`segmentation_rules_draft.yaml`](segmentation_rules_draft.yaml), thay vì chỉ
nằm trong prose hoặc source code. File config hiện là artifact review cho
`S2-C360-02`; `S2-C360-03` đã triển khai logic rule cố định theo Rule Definition
đã phê duyệt. S2-C360-06 delivered an isolated JSON-only experiment; generic YAML/JSON loading remains Sprint 3 scope.
Thay đổi config draft không đồng nghĩa rule production đã được phê duyệt.

Primary segment vẫn chỉ có một giá trị theo precedence. Output draft luôn có
`secondary_flags` dạng list; list rỗng nếu không có flag được cấu hình. Sau khi
chọn primary, evaluator kiểm tra độc lập một số rule flag quan trọng. Primary
`SEG_VIP` vẫn yêu cầu `recency_days <= 180`; riêng secondary flag VIP chỉ dùng
các sàn RFM/Monetary/Frequency để giữ lại tín hiệu giá trị của customer đang có
nguy cơ rời bỏ.

```text
if VIP_value_flag_matches and primary_segment != VIP:
    secondary_flags.append("VIP")
```

Ví dụ customer vừa Churn Risk vừa VIP:

```json
{
  "segment": "Churn Risk",
  "secondary_flags": ["VIP"],
  "rule_id": "SEG_CHURN_RISK"
}
```

Flag không thay đổi precedence, không tạo segment thứ hai và không được dùng để
né pre-validation.

## 8. Production follow-ups

Các mục này phải được chốt trước khi chuyển từ draft sang production rule:

1. Threshold VIP/High Value/New Customer là approved draft; vẫn cần sensitivity
   trên dữ liệu Team A thật trước production.
2. Draft tiếp tục chỉ nhận USD; việc mở rộng currency/conversion, nếu có, là
   quyết định production riêng.
3. Xác nhận `created_at`, timezone và khả năng truy lịch sử customer đủ để phân biệt New
   Customer với customer cũ không có booking trong snapshot.
4. Giữ RFM-only theo [`S2-DOC-03`](../minh/score_formula.md); chỉ thêm Engagement
   sau khi có input và scope-change được duyệt riêng.
5. Chạy pre-validation và sensitivity analysis trước khi phát hành rule version.

## 9. Acceptance checklist

- [x] Định nghĩa `SEG_CHURN_RISK` và boundary `181–365` ngày.
- [x] Định nghĩa `SEG_INACTIVE` và boundary `> 365` ngày.
- [x] Định nghĩa đề xuất cho `SEG_VIP` và điều kiện sàn Monetary/Frequency/Recency.
- [x] Định nghĩa đề xuất cho `SEG_HIGH_VALUE`.
- [x] Định nghĩa đề xuất cho `SEG_NEW_CUSTOMER` mà không dùng `booking_count = 0` đơn độc.
- [x] Định nghĩa `SEG_POTENTIAL_FALLBACK`.
- [x] Ghi rõ precedence, boundary, missing data và explanation.
- [x] Lead phê duyệt threshold VIP/High Value/New Customer cho approved draft.
- [x] Chốt draft chỉ dùng USD, không quy đổi currency.
- [x] Chốt contract `secondary_flags`, gồm secondary VIP flag.
- [ ] Team A xác nhận timezone/profile lifecycle semantics trước production.
- [x] Triển khai và chạy bộ test rule — `S2-C360-03`.
