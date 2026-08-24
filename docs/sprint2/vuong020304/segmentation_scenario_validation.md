# S2-C360-04 - Segmentation Scenario Validation

## Mục đích

Tài liệu này ghi nhận việc kiểm tra khả năng giải thích kết quả segmentation bằng
các kịch bản kinh doanh đại diện. Tám kịch bản được replay qua
`segment_customer(feature_row, profile_row)` bằng logic hiện tại; không thay đổi
segmentation rule trong quá trình kiểm tra.

## Snapshot và contract chung

- `as_of_date = 2026-07-23`
- `data_version = sprint1`
- `rule_version = s2-segmentation-draft-v1`
- RFM-only score dùng các component `R`, `F`, `M`; `engagement_score = null`.
- Precedence: `Churn Risk` -> `VIP` -> `High Value` -> `New Customer` -> `Inactive` -> `Potential` fallback.
- `secondary_flags` chỉ có thể là `[]` hoặc `["VIP"]`.
- Các ngày booking bên dưới được tính lùi từ `as_of_date`; dữ liệu dùng cho validation là dữ liệu mẫu không nhạy cảm.

## SC-01 - VIP đang hoạt động

**Mục tiêu:** Xác nhận customer có giá trị và tần suất cao, đồng thời vừa giao dịch,
được xếp vào VIP.

**Input:** `customer_id=1001`, `created_at=2026-01-01T00:00:00+00:00`,
`booking_count=5`, `total_revenue=350.00`, `avg_spending=70.00`,
`days_since_last_booking=30`, `last_booking_date=2026-06-23`.

**RFM replay:** `R=5`, `F=4`, `M=4`, `rfm_sum=13`, `customer_score=83`.

**Rule basis:** `rfm_sum >= 10`, `M >= 3`, `booking_count >= 5`, và recency `<= 180`;
đạt `SEG_VIP` trước khi xét các rule thấp hơn.

**Expected/actual:** `segment=VIP`, `rule_id=SEG_VIP`, `secondary_flags=[]`;
explanation nêu `RFM sum 13`, `M score 4`, frequency `5` và recency `30` ngày.

**Ý nghĩa kinh doanh:** Ưu đãi đặc quyền và chương trình giữ chân cho customer có
giá trị cao còn hoạt động.

**Kết quả: PASS**

## SC-02 - High Value nhưng chưa đủ VIP

**Mục tiêu:** Xác nhận customer có giá trị tốt nhưng chưa đạt điều kiện VIP được
xếp vào High Value.

**Input:** `customer_id=1002`, `created_at=2025-01-01T00:00:00+00:00`,
`booking_count=1`, `total_revenue=120.00`, `avg_spending=120.00`,
`days_since_last_booking=60`, `last_booking_date=2026-05-24`.

**RFM replay:** `R=4`, `F=2`, `M=3`, `rfm_sum=9`, `customer_score=50`.

**Rule basis:** `7 <= rfm_sum <= 9`, `M >= 3`, recency `<= 180`; không đạt điều kiện
VIP vì `rfm_sum < 10` và `booking_count < 5`, nên áp dụng `SEG_HIGH_VALUE`.

**Expected/actual:** `segment=High Value`, `rule_id=SEG_HIGH_VALUE`,
`secondary_flags=[]`; explanation nêu `RFM sum 9`, `M score 3`, recency `60` và
chưa đạt VIP.

**Ý nghĩa kinh doanh:** Ưu tiên upsell/cross-sell để tăng frequency và đưa customer
đến nhóm VIP.

**Kết quả: PASS**

## SC-03 - Churn Risk ở biên dưới

**Mục tiêu:** Xác nhận customer có booking hợp lệ gần nhất cách as-of date 181 ngày
được đưa vào Churn Risk.

**Input:** `customer_id=1003`, `created_at=2025-01-01T00:00:00+00:00`,
`booking_count=1`, `total_revenue=10.00`, `avg_spending=10.00`,
`days_since_last_booking=181`, `last_booking_date=2026-01-23`.

**RFM replay:** `R=2`, `F=2`, `M=2`, `rfm_sum=6`, `customer_score=25`.

**Rule basis:** recency nằm trong khoảng inclusive `[181..365]`, nên áp dụng
`SEG_CHURN_RISK` trước VIP, High Value và Inactive.

**Expected/actual:** `segment=Churn Risk`, `rule_id=SEG_CHURN_RISK`,
`secondary_flags=[]`; explanation nêu khoảng `[181..365]`.

**Ý nghĩa kinh doanh:** Kích hoạt chiến dịch win-back sớm trước khi customer trở
thành Inactive.

**Kết quả: PASS**

## SC-04 - New Customer

**Mục tiêu:** Xác nhận profile mới, chưa có booking và chưa có paid transaction hợp
 lệ được xếp vào New Customer.

**Input:** `customer_id=1004`, `created_at=2026-07-13T00:00:00+00:00`,
`booking_count=0`, `total_revenue=0`, `avg_spending=null`,
`days_since_last_booking=null`, `last_booking_date=null`.

**RFM replay:** `R=1`, `F=1`, `M=1`, `rfm_sum=3`, `customer_score=0`.

**Rule basis:** profile age là `10` ngày, `booking_count=0`, không có paid
transaction hợp lệ và `avg_spending IS NULL`; áp dụng `SEG_NEW_CUSTOMER`.

**Expected/actual:** `segment=New Customer`, `rule_id=SEG_NEW_CUSTOMER`,
`secondary_flags=[]`; explanation nêu profile age `10` ngày và chưa có paid
transaction hợp lệ.

**Ý nghĩa kinh doanh:** Onboarding và khuyến khích customer thực hiện booking đầu
tiên.

**Kết quả: PASS**

## SC-05 - Inactive ở biên trên

**Mục tiêu:** Xác nhận customer có booking hợp lệ nhưng đã quá 365 ngày không hoạt
động được xếp vào Inactive.

**Input:** `customer_id=1005`, `created_at=2025-01-01T00:00:00+00:00`,
`booking_count=1`, `total_revenue=10.00`, `avg_spending=10.00`,
`days_since_last_booking=366`, `last_booking_date=2025-07-22`.

**RFM replay:** `R=1`, `F=2`, `M=2`, `rfm_sum=5`, `customer_score=17`.

**Rule basis:** recency `> 365`, không thuộc Churn Risk `[181..365]`; áp dụng
`SEG_INACTIVE`.

**Expected/actual:** `segment=Inactive`, `rule_id=SEG_INACTIVE`,
`secondary_flags=[]`; explanation nêu ngưỡng `Inactive >365 ngày`.

**Ý nghĩa kinh doanh:** Reactivation dài hạn hoặc loại khỏi các chiến dịch ngắn hạn
để tránh lãng phí ưu đãi.

**Kết quả: PASS**

## SC-06 - Potential fallback cho customer hoạt động giá trị thấp

**Mục tiêu:** Xác nhận customer còn hoạt động nhưng không đủ điều kiện cho rule
chuyên biệt được đưa vào fallback Potential.

**Input:** `customer_id=1006`, `created_at=2025-01-01T00:00:00+00:00`,
`booking_count=1`, `total_revenue=10.00`, `avg_spending=10.00`,
`days_since_last_booking=30`, `last_booking_date=2026-06-23`.

**RFM replay:** `R=5`, `F=2`, `M=2`, `rfm_sum=9`, `customer_score=50`.

**Rule basis:** không đạt High Value vì `M score=2 < 3`; không đạt VIP, Churn Risk,
New Customer hoặc Inactive; áp dụng `SEG_POTENTIAL_FALLBACK`.

**Expected/actual:** `segment=Potential`, `rule_id=SEG_POTENTIAL_FALLBACK`,
`secondary_flags=[]`; explanation nêu customer không khớp rule chuyên biệt.

**Ý nghĩa kinh doanh:** Nurture để tăng frequency hoặc monetary trước khi đưa vào
nhóm giá trị cao hơn.

**Kết quả: PASS**

## SC-07 - Precedence: Churn Risk thắng tín hiệu VIP

**Mục tiêu:** Xác nhận khi customer có tín hiệu giá trị VIP nhưng recency rơi vào
Churn Risk, segment chính là Churn Risk và vẫn giữ flag VIP.

**Input:** `customer_id=1007`, `created_at=2025-01-01T00:00:00+00:00`,
`booking_count=5`, `total_revenue=350.00`, `avg_spending=70.00`,
`days_since_last_booking=200`, `last_booking_date=2026-01-04`.

**RFM replay:** `R=2`, `F=4`, `M=4`, `rfm_sum=10`, `customer_score=58`.

**Rule basis:** các điều kiện tín hiệu VIP (`rfm_sum >= 10`, `M >= 3`,
`booking_count >= 5`) đạt, nhưng recency `200` nằm trong Churn Risk `[181..365]`.
Theo precedence, `SEG_CHURN_RISK` được chọn trước; tín hiệu VIP được phát ra dưới
dạng `secondary_flags=["VIP"]`.

**Expected/actual:** `segment=Churn Risk`, `rule_id=SEG_CHURN_RISK`,
`secondary_flags=["VIP"]`; explanation chính nêu Churn Risk và khoảng recency.

**Ý nghĩa kinh doanh:** Dùng thông điệp win-back ưu tiên cho customer giá trị cao,
không dùng ưu đãi VIP thông thường như thể customer vẫn đang active.

**Kết quả: PASS**

## SC-08 - Fallback: booking_count=0 không đồng nghĩa New Customer

**Mục tiêu:** Phân biệt customer chưa có booking trong Booking Count Scope với
customer hoàn toàn chưa có paid transaction.

**Input:** `customer_id=1008`, `created_at=2026-07-13T00:00:00+00:00`,
`booking_count=0`, `total_revenue=120.00`, `avg_spending=120.00`,
`days_since_last_booking=null`, `last_booking_date=null`.

**RFM replay:** `R=1`, `F=1`, `M=3`, `rfm_sum=5`, `customer_score=17`.

**Rule basis:** `booking_count=0` nhưng `total_revenue` và `avg_spending` đều có giá
trị, nên không thỏa điều kiện New Customer (`avg_spending IS NULL`). Không có rule
chuyên biệt nào khác phù hợp; áp dụng `SEG_POTENTIAL_FALLBACK`.

**Expected/actual:** `segment=Potential`, `rule_id=SEG_POTENTIAL_FALLBACK`,
`secondary_flags=[]`; explanation nêu fallback Potential.

**Ý nghĩa kinh doanh:** Không gửi onboarding cho customer đã có dấu hiệu giao dịch;
đưa vào luồng nurture phù hợp với dữ liệu paid transaction.

**Kết quả: PASS**

## Kết luận và bằng chứng chạy lại

Tất cả tám kịch bản đạt expected output: mỗi customer nhận đúng một segment trong
sáu giá trị cho phép, không có segment null, rule ID và explanation truy vết được
quyết định, precedence Churn Risk được chứng minh, và Potential fallback được phân
biệt rõ với New Customer.

Bằng chứng tự động liên quan:

- `tests/unit/test_segmentation.py::test_vip_output_is_explainable`
- `tests/unit/test_segmentation.py::test_high_value_is_selected_when_vip_does_not_match`
- `tests/unit/test_segmentation.py::test_recency_boundaries`
- `tests/unit/test_segmentation.py::test_new_customer_profile_age_boundaries`
- `tests/unit/test_segmentation.py::test_booking_count_zero_does_not_imply_new_customer_when_paid_transaction_exists`
- `tests/unit/test_segmentation.py::test_churn_risk_takes_precedence_and_keeps_vip_secondary_flag`
- `tests/contract/test_sprint2_segmentation_scenarios.py`

Chạy lại bằng:

```powershell
pytest tests/unit/test_segmentation.py tests/contract/test_sprint2_segmentation_scenarios.py -q
```
