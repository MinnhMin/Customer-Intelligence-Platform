# S2-C360-05 Customer Persona Experiment

| Thuộc tính | Giá trị |
|---|---|
| Trạng thái | Experimental, documentation-only |
| Phạm vi | Persona catalog và feature mapping; không có runtime evaluator |
| Đầu vào tham chiếu | Customer Feature Dataset, Customer Segmentation, Customer Score Dataset |
| Không thay đổi | Feature Dataset, segmentation, score, API, Dashboard, Team A contract |

## 1. Mục đích và nguyên tắc

Persona là góc nhìn nghiệp vụ phục vụ thử nghiệm insight hoặc recommendation
sau này; không phải primary segment. Catalog này xác định rõ tín hiệu nào đã
có và tín hiệu nào còn thiếu, nên không tạo customer assignment trong runtime.

- Một customer may overlap giữa nhiều persona khi các rule tương lai có đủ tín
  hiệu độc lập.
- Một customer luôn có exactly one primary segment trong sáu segment Sprint 2:
  Churn Risk, VIP, High Value, New Customer, Inactive, hoặc Potential.
- `secondary_flags = ["VIP"]` là evidence bổ sung của segmentation, không phải
  persona mới.
- Mọi đánh giá chỉ thuộc cùng `as_of_date` và `data_version` của input
  snapshot. Catalog không tự điền feature `NULL` hoặc suy diễn feature thiếu.

Nguồn chuẩn: [Feature Dataset Contract](../../sprint1/minh/feature_dataset_contract.md),
[Segmentation Framework](segmentation_framework.md),
[Segmentation Rule Definition](segmentation_rule_definition.md), và
[Customer Score Definition](../../sprint1/minh/customer_score_definition.md).

## 2. Feature-support matrix

| Tín hiệu | Nguồn chuẩn | Trạng thái | Persona sử dụng | Ghi chú |
|---|---|---|---|---|
| `segment` | Customer Segmentation | Available | Luxury | Bằng chứng giá trị/loyalty đã có precedence. |
| `customer_score` | Customer Score Dataset | Available | Luxury | RFM-only score, không phải preference score. |
| `avg_spending` | Customer Feature Dataset | Available khi có paid transaction hợp lệ | Luxury | Chi tiêu trung bình trên paid booking; `NULL` khi không có paid transaction hợp lệ. |
| `total_revenue` | Customer Feature Dataset | Available | Luxury | Tổng paid revenue, USD; không suy ra loại chuyến đi. |
| `party_size` | Chưa có | Missing | Family | Cần tổng số khách trong mỗi booking. |
| `child_count` | Chưa có | Missing | Family | Cần số trẻ em/dependent trong mỗi booking. |
| `family_room_signal` | Chưa có | Missing | Family | Cần room type hoặc family-package booking đã chuẩn hóa. |
| `trip_purpose` | Chưa có | Missing | Business | Cần business/leisure/other do nguồn xác nhận. |
| `corporate_account_id` | Chưa có | Missing | Business | Cần liên kết booking/customer với corporate account. |
| `company_booking_signal` | Chưa có | Missing | Business | Cần cờ hoặc booking channel do Team A định nghĩa. |

`gender`, `nationality`, `favorite_location`, `favorite_hotel_id`, và
`Hotel.star_rating` không phải tín hiệu thay thế cho Family hoặc Business.
Chúng không được dùng làm proxy trong thử nghiệm này.

## 3. Persona catalog

### 3.1 Luxury Traveler

**Mục đích nghiệp vụ:** nhận diện candidate có tín hiệu giá trị và loyalty cao
để thử nghiệm nội dung premium. Persona này không khẳng định khách đã chọn
resort/luxury room, vì Feature Dataset không có preference hoặc product-tier
signal.

**Trạng thái:** experimentally evaluable, chỉ như value/loyalty proxy.

**Candidate rule (không phải production rule):**

```text
segment IN {VIP, High Value}
AND avg_spending IS NOT NULL
```

`customer_score` và `total_revenue` là evidence mô tả đi kèm; catalog không
đặt monetary threshold mới. Ngưỡng giá trị đã được kiểm soát bởi rule primary
segment và RFM-only score hiện hành. Rule này không tạo segment thứ bảy và
không ghi kết quả vào API/Dataset.

| Ví dụ | Snapshot input | Kết quả thử nghiệm | Lý do |
|---|---|---|---|
| Khớp | `segment=VIP`, `avg_spending="950.00"`, `customer_score=93`, `total_revenue="9500.00"` | Luxury Traveler candidate | Có segment giá trị/loyalty cao và paid-spending signal. |
| Không khớp | `segment=New Customer`, `avg_spending=NULL`, `customer_score=0`, `total_revenue="0"` | Không phải candidate | Chưa có paid-spending signal và không có segment giá trị/loyalty cao. |

### 3.2 Family Traveler

**Mục đích nghiệp vụ:** về sau nhận diện nhu cầu lưu trú cho nhóm gia đình để
đánh giá family offer hoặc room/package phù hợp.

**Trạng thái:** not evaluable. Không có `party_size`, `child_count`, hoặc
`family_room_signal` trong Customer Feature Dataset hay approved persona
feature definition.

**Future candidate rule (chưa được chạy):**

```text
(party_size >= 3
AND child_count >= 1)
OR family_room_signal = true
```

Rule trên chỉ là giả thuyết nghiệp vụ. Precedence, khoảng thời gian quan sát,
và điều kiện kết hợp cuối cùng cần được phê duyệt cùng feature definition.

| Ví dụ | Snapshot input | Kết quả thử nghiệm | Lý do |
|---|---|---|---|
| Khớp trong tương lai | `party_size=4`, `child_count=2`, `family_room_signal=true` | Family Traveler candidate sau khi definition được duyệt | Có tín hiệu trực tiếp về nhóm gia đình. |
| Không thể đánh giá hiện tại | `segment=VIP`, `booking_count=8`, `avg_spending="950.00"` | not evaluable | Giá trị/booking frequency không cho biết khách đi cùng gia đình. |

### 3.3 Business Traveler

**Mục đích nghiệp vụ:** về sau nhận diện nhu cầu lưu trú công tác để đánh giá
business package, flexible check-in, hoặc corporate offer phù hợp.

**Trạng thái:** not evaluable. Không có `trip_purpose`, `corporate_account_id`,
hoặc `company_booking_signal` trong Customer Feature Dataset hay approved
persona feature definition.

**Future candidate rule (chưa được chạy):**

```text
trip_purpose = "business"
OR corporate_account_id IS NOT NULL
OR company_booking_signal = true
```

Rule trên chỉ là giả thuyết nghiệp vụ. Cần phê duyệt semantic của mỗi tín hiệu
và policy giải quyết các tín hiệu mâu thuẫn trước khi dùng để gán persona.

| Ví dụ | Snapshot input | Kết quả thử nghiệm | Lý do |
|---|---|---|---|
| Khớp trong tương lai | `trip_purpose="business"`, `corporate_account_id="CORP-42"` | Business Traveler candidate sau khi definition được duyệt | Có business-purpose/corporate signal trực tiếp. |
| Không thể đánh giá hiện tại | `segment=VIP`, `booking_count=12`, `days_since_last_booking=10` | not evaluable | Tần suất và recency không cho biết mục đích chuyến đi. |

## 4. Overlap và quan hệ với primary segment

| Tình huống tương lai | Persona có thể cùng xuất hiện | Primary segment vẫn giữ |
|---|---|---|
| VIP có `family_room_signal=true` | Luxury Traveler và Family Traveler | VIP |
| High Value có `trip_purpose="business"` | Luxury Traveler và Business Traveler | High Value |
| Customer có family và business signal ở các booking khác nhau | Family Traveler và Business Traveler | Một trong sáu segment theo precedence hiện hành |

Overlap là hợp lệ vì persona trả lời mục đích hoặc nhu cầu có thể cùng tồn tại;
primary segment trả lời một phân loại giá trị/lifecycle duy nhất. Không có
persona nào sửa, override, hoặc tái tính `segment_customer()`.

## 5. Điều kiện để Family và Business chuyển sang evaluable

Mỗi feature mới phải có definition được phê duyệt trước khi production hoặc
runtime persona rule tham chiếu nó:

| Persona | Feature tối thiểu | Bắt buộc trong feature definition |
|---|---|---|
| Family | `party_size` cùng `child_count` hoặc `family_room_signal` | Field name, Team A source, formula/aggregation theo customer và as-of date, data type, `NULL` policy, data-quality checks. |
| Business | `trip_purpose` hoặc `corporate_account_id`/`company_booking_signal` | Field name, Team A source, formula/aggregation theo customer và as-of date, data type, `NULL` policy, data-quality checks. |

Nếu feature cần thiết bị thiếu ở một snapshot, future evaluator phải trả
`NOT_EVALUATED_MISSING_FEATURE`, không coi điều kiện là đúng hoặc tự suy diễn
giá trị.

## 6. S2-C360-05 acceptance checklist

- [x] Luxury Traveler, Family Traveler, và Business Traveler đều có mục đích
  nghiệp vụ, feature/rule support, cùng ví dụ khớp và không khớp.
- [x] Catalog nêu rõ personas may overlap và customer vẫn có exactly one
  primary segment.
- [x] Family/Business nêu missing feature definitions cụ thể, không dùng proxy.
- [x] Catalog là documentation-only và không thay đổi Sprint 2 runtime hoặc
  approved contract.
