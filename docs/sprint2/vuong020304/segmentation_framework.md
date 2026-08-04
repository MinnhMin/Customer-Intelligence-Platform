# S2-C360-01: Segmentation Framework và Precedence

| Field | Value |
|---|---|
| **Task** | `S2-C360-01` — Định nghĩa Segmentation Framework và precedence |
| **Owner** | Cao Đặng Quốc Vương |
| **Priority** | P0 |
| **Status** | `DONE` |
| **Input** | Customer Profile, Customer Feature Dataset, Business Metrics và Data Quality Report của Sprint 1 |
| **Next task** | `S2-C360-04` — Kiểm tra khả năng giải thích segment bằng các kịch bản kinh doanh |

## 1. Mục tiêu

Framework này chốt cấu trúc chung để biến Customer Profile và Customer Feature
Dataset thành một segment duy nhất cho mỗi customer hợp lệ. Tài liệu chỉ chốt
tập segment, input, điều kiện đủ để phân loại, precedence và fallback; chưa chốt
threshold nghiệp vụ hoặc triển khai rule production.

Segmentation Sprint 2 phục vụ bốn quyết định kinh doanh:

- **VIP identification:** nhận diện và ưu tiên chăm sóc khách hàng giá trị cao.
- **Churn risk:** phát hiện khách có nguy cơ rời bỏ để thực hiện hoạt động giữ chân.
- **Upsell:** tìm nhóm có giá trị hoặc tiềm năng để đề xuất dịch vụ phù hợp.
- **Voucher targeting:** chọn đúng nhóm thay vì gửi ưu đãi đại trà.

## 2. Tập segment chính thức

Mỗi customer hợp lệ phải nhận đúng **một** trong sáu giá trị sau. Không trả danh
sách segment, giá trị ngoài tập hoặc `null`.

| Segment | Vai trò nghiệp vụ ở framework |
|---|---|
| `VIP` | Nhóm cần ưu tiên chăm sóc vì giá trị hoặc mức độ gắn bó cao theo rule đã được duyệt. |
| `High Value` | Nhóm có giá trị cao nhưng chưa đạt điều kiện `VIP`. |
| `Potential` | Nhóm có tiềm năng hoặc là fallback cho customer hợp lệ chưa khớp rule chuyên biệt. |
| `New Customer` | Nhóm customer mới theo các tín hiệu profile/lifecycle được xác nhận; không suy ra chỉ từ một metric đơn lẻ. |
| `Inactive` | Nhóm customer đã từng có hoạt động nhưng không còn hoạt động trong khoảng thời gian do rule chính thức xác định. |
| `Churn Risk` | Nhóm có dấu hiệu rời bỏ và cần ưu tiên chiến dịch giữ chân. |

Tên và chữ hoa/thường của sáu giá trị là contract nội bộ của Sprint 2. API,
Customer Score Dataset và Dashboard phải sử dụng cùng các giá trị này.

## 3. Input và grain

### 3.1. Grain và snapshot

Segmentation chạy tại grain `(customer_id, as_of_date)` và chỉ sử dụng dữ liệu
của cùng một snapshot:

```text
Customer Profile
  + Customer Feature Dataset
  + Data Quality / eligibility result
  + run_id, as_of_date, data_version
  -> một segment cho mỗi customer_id
```

Quy tắc snapshot:

- `as_of_date` là ngày chốt dùng để đọc các metric có tính thời gian.
- Profile, Feature Dataset, rule version và kết quả segmentation phải thuộc
  cùng một lần chạy logic.
- Không trộn feature của các `run_id`, `as_of_date` hoặc `data_version` khác nhau.
- Kết quả phải lưu `customer_id`, `segment`, `rule_id`, `rule_version`,
  `as_of_date`, `data_version`, `secondary_flags` và `explanation` để truy vết.

### 3.2. Các field nguồn

| Nhóm | Field | Vai trò |
|---|---|---|
| Identity | `customer_id` | Khóa liên kết profile và feature; bắt buộc. |
| Profile | `name`, `gender`, `birthday`, `nationality`, `created_at`, `updated_at` | Tín hiệu profile/lifecycle khi một rule đã được phê duyệt sử dụng. |
| Booking | `booking_count`, `first_booking_date`, `last_booking_date`, `days_since_last_booking` | Tín hiệu tần suất, recency và trạng thái hoạt động. |
| Revenue | `total_revenue`, `avg_spending` | Tín hiệu giá trị customer theo Business Definition. |
| Hotel | `favorite_hotel_id`, `favorite_location` | Tín hiệu hành vi hoặc context khi rule tương ứng được duyệt. |
| RFM mở rộng | `recency_days`, `frequency_cnt`, `monetary_amt`, `r_score`, `f_score`, `m_score`, `rfm_sum` | Input experimental từ Sprint 1; phải được thay thế/đối chiếu theo Score Formula Sprint 2. |
| Metadata | `run_id`, `as_of_date`, `data_version` | Bảo đảm reproducibility và đối soát output. |

`engagement_score` chưa có trong Sprint 1. Nó là input của scoring framework
Sprint 2 và được chốt tại `S2-DOC-03`; không tự tạo hoặc suy diễn từ field không
có trong dữ liệu.

## 4. Eligibility và ranh giới Data Quality

Segmentation chỉ nhận customer đã vượt qua pre-validation. Eligibility tối thiểu:

- Customer Profile đã được identity resolution chấp nhận.
- Có đúng một feature row cho `(customer_id, as_of_date)`.
- Feature row dùng đúng `data_version` và `run_id` của snapshot đang xử lý.
- Các field bắt buộc của rule đang được đánh giá có giá trị hợp lệ theo
  Business Definition.
- Không có lỗi dữ liệu khiến row bị quarantine hoặc bị loại khỏi output Sprint 1.

Các trường hợp sau không được ép vào một segment:

- Customer bị quarantine ở identity resolution.
- Feature row bị thiếu hoặc trùng grain.
- Revenue/booking/feature không vượt qua pre-validation Sprint 2.
- Dữ liệu thiếu khiến không thể đánh giá một field bắt buộc của rule.

Các row không đủ điều kiện phải được chuyển sang danh sách reject/quarantine
có `customer_id` hoặc row identifier, field lỗi và reason. `Potential` chỉ là
fallback cho **customer hợp lệ**, không phải nơi chứa lỗi dữ liệu.

## 5. Precedence và fallback

Precedence được xét từ trên xuống dưới. Khi một customer khớp nhiều rule, chỉ
rule đầu tiên trong danh sách được chọn:

```text
1. Churn Risk
2. VIP
3. High Value
4. New Customer
5. Inactive
6. Potential (fallback)
```

### 5.1. Lý do thứ tự

| Thứ tự | Segment | Lý do ưu tiên |
|---:|---|---|
| 1 | `Churn Risk` | Nguy cơ mất customer cần được phát hiện trước để kích hoạt giữ chân. |
| 2 | `VIP` | Nếu customer vừa có giá trị cao vừa có tín hiệu khác, chính sách chăm sóc VIP vẫn cần được giữ riêng; tuy nhiên theo framework này Churn Risk là cảnh báo cần ưu tiên hơn. |
| 3 | `High Value` | Ưu tiên customer có giá trị cao nhưng chưa thuộc VIP hoặc Churn Risk. |
| 4 | `New Customer` | Giữ riêng nhóm lifecycle mới sau khi đã loại các trạng thái rủi ro/giá trị cao hơn. |
| 5 | `Inactive` | Phục hồi customer đã từng hoạt động nhưng không khớp nhóm ưu tiên trước đó. |
| 6 | `Potential` | Fallback hợp lệ cho customer không khớp rule chuyên biệt. |

### 5.2. Fallback

Nếu customer hợp lệ không khớp rule chuyên biệt nào, kết quả là:

```text
segment = Potential
rule_id = SEG_POTENTIAL_FALLBACK
explanation = Không khớp rule chuyên biệt; áp dụng fallback Potential.
```

Fallback phải tất định: cùng input snapshot và cùng rule version luôn trả cùng
segment, `rule_id` và explanation. Không tạo thêm segment `Unknown` hoặc
`Unclassified` vì Sprint 2 yêu cầu output thuộc đúng sáu segment.

### 5.3. Không suy diễn New Customer

Sprint 1 đã chốt rằng `booking_count = 0` **không đồng nghĩa Customer chưa từng
đặt phòng**: Paid Transaction Scope và Booking Count Scope là hai scope độc lập.
Vì vậy, `booking_count = 0` không được tự nó kích hoạt `New Customer`. Rule
`New Customer` phải dùng tín hiệu lifecycle đã được định nghĩa và phê duyệt ở
`S2-C360-02`.

## 6. Output contract của framework

Mỗi kết quả segmentation hợp lệ tối thiểu có:

```json
{
  "customer_id": 1,
  "segment": "Potential",
  "rule_id": "SEG_POTENTIAL_FALLBACK",
  "rule_version": "sprint2-segmentation-v1",
  "as_of_date": "2026-07-23",
  "data_version": "sprint1",
  "secondary_flags": [],
  "explanation": "Không khớp rule chuyên biệt; áp dụng fallback Potential."
}
```

`rule_version` ở ví dụ chỉ là version contract minh họa; threshold và rule
production chưa được chốt trong task này.

`secondary_flags` là danh sách tín hiệu phụ, không tạo thêm segment. Với draft
config hiện tại, giá trị hợp lệ là list rỗng hoặc `VIP`; không lặp flag và không
đưa `VIP` vào list khi primary segment đã là VIP. Ví dụ customer khớp cả Churn
Risk và VIP sẽ có `segment = "Churn Risk"` cùng `secondary_flags = ["VIP"]`.

## 7. Ma trận precedence cần kiểm thử

| Kịch bản | Rule khớp | Kết quả bắt buộc |
|---|---|---|
| Customer khớp `Churn Risk` và `VIP` | Churn Risk, VIP | `Churn Risk` |
| Customer khớp `VIP` và `High Value` | VIP, High Value | `VIP` |
| Customer khớp `High Value` và `New Customer` | High Value, New Customer | `High Value` |
| Customer khớp `New Customer` và `Inactive` | New Customer, Inactive | `New Customer` |
| Customer khớp `Inactive` và không có rule cao hơn | Inactive | `Inactive` |
| Customer hợp lệ không khớp rule chuyên biệt | Không có | `Potential` fallback |
| Customer bị quarantine hoặc thiếu feature bắt buộc | Không đủ điều kiện | Reject/quarantine, không gán segment |
| Customer có `booking_count = 0` nhưng có revenue hợp lệ | Không được suy diễn | Chờ rule lifecycle đã được phê duyệt; không tự gán `New Customer` |

## 8. Phạm vi chuyển sang task tiếp theo

`S2-C360-02` sẽ tài liệu hóa cho từng segment:

- mục đích kinh doanh và quyết định được hỗ trợ;
- field nguồn và toán tử;
- threshold, điều kiện biên và precedence cụ thể;
- policy khi field thiếu;
- ví dụ đạt/không đạt;
- `rule_id`, `rule_version` và explanation.

Không dùng các threshold Gold/Silver/Bronze experimental của `S1-ANL-05` làm
threshold production cho sáu segment nếu chưa có quyết định mới từ Lead và
chưa chạy validation trên dữ liệu phù hợp.

## 9. Acceptance checklist

- [x] Chốt đúng sáu giá trị segment được phép.
- [x] Chốt grain `(customer_id, as_of_date)` và input snapshot.
- [x] Chốt eligibility và ranh giới reject/quarantine.
- [x] Chốt precedence `Churn Risk -> VIP -> High Value -> New Customer -> Inactive`.
- [x] Chốt `Potential` là fallback cuối cùng cho customer hợp lệ.
- [x] Chốt customer không đủ điều kiện không bị ép vào fallback.
- [x] Chốt `booking_count = 0` không tự suy ra `New Customer`.
- [x] Chốt output cần rule/version/explanation để giải thích và tái lập.
- [ ] Threshold và rule chi tiết của sáu segment — `S2-C360-02`.
- [x] Logic chạy và bộ kiểm thử rule — `S2-C360-03`.
