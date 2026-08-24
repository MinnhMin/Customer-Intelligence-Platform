# Customer Dictionary

| Field | Value |
|---|---|
| **Task** | `S1-DOC-01` — Customer Dictionary và Business Definition |
| **Owner** | Cao Đặng Quốc Vương |
| **Phạm vi** | Customer Dataset và Customer Feature Dataset Sprint 1 |

Tài liệu này là điểm đọc tổng hợp cho hai dataset đầu ra. Công thức nghiệp vụ chính thức nằm tại [Business Definition](sprint1/minh/business_definition.md); schema Feature Dataset đầy đủ nằm tại [Customer Feature Dataset Contract](sprint1/minh/feature_dataset_contract.md). Không cập nhật công thức độc lập tại đây.

## 1. Phân biệt hai dataset

| Dataset | Grain | Logical key | Mục đích |
|---|---|---|---|
| Customer Dataset | Một canonical Customer Profile cho mỗi Customer được chấp nhận | `customer_id` | Thông tin hồ sơ và identity đã chuẩn hóa |
| Customer Feature Dataset | Một dòng cho mỗi Customer được chấp nhận tại ngày chốt | (`customer_id`, `as_of_date`) | Metric/feature dẫn xuất phục vụ phân tích và Sprint 2 |

Quan hệ:

```text
Customer Dataset.customer_id = Customer Feature Dataset.customer_id
```

Customer không có Booking trong Booking Count Scope vẫn xuất hiện trong cả hai dataset.

## 2. Customer Dataset

| Field | Ý nghĩa | Nguồn | Kiểu JSON | Nullable | Xử lý / default | Ví dụ |
|---|---|---|---|:---:|---|---|
| `customer_id` | Canonical Customer ID | `CustomerRead.id` | integer | Không | Giữ nguyên; không thay bằng email/phone | `5` |
| `name` | Tên khách hàng | `CustomerRead.full_name` | string | Không | Trim và gộp khoảng trắng liên tiếp | `"Yuki Tanaka"` |
| `email` | Email chuẩn hóa | `CustomerRead.email` | string | Có sau DQ | Trim, lowercase; invalid dùng giá trị hợp lệ gần nhất, không có thì `null` | `"yuki@example.com"` |
| `phone` | Số điện thoại chuẩn hóa | `CustomerRead.phone` | string | Có sau DQ | Bỏ ký tự định dạng; `00` đầu chuỗi đổi thành `+`; invalid dùng giá trị hợp lệ gần nhất, không có thì `null` | `"0910000005"` |
| `gender` | Giới tính nguồn | `CustomerRead.gender` | string | Có | Giữ giá trị nguồn; thiếu trả `null` | `null` |
| `birthday` | Ngày sinh | `CustomerRead.date_of_birth` | string `YYYY-MM-DD` | Có | Đổi tên field, xuất ISO date; thiếu trả `null` | `"1992-09-30"` |
| `nationality` | Quốc tịch nguồn | `CustomerRead.nationality` | string | Có | Giữ giá trị nguồn; thiếu trả `null` | `"Japanese"` |
| `created_at` | Thời điểm tạo record nguồn | `CustomerRead.created_at` | ISO 8601 string | Không | Giữ timestamp nguồn | `"2026-07-23T00:00:00+00:00"` |
| `updated_at` | Thời điểm cập nhật record nguồn | `CustomerRead.updated_at` | ISO 8601 string | Không | Giữ timestamp nguồn; dùng chọn canonical record mới nhất | `"2026-07-23T00:00:00+00:00"` |

### Identity và Data Quality

- `customer_id` là identity chính; email/phone chỉ hỗ trợ phát hiện collision và không được đổi ID.
- Cùng `customer_id`: chọn cohort có `updated_at` mới nhất; conflict tại timestamp mới nhất thì quarantine toàn nhóm.
- Khác `customer_id` nhưng trùng normalized email/phone: giữ các Profile riêng, ghi `identity_collision`, vô hiệu hóa field đó cho identity matching.
- Email/phone invalid chỉ bị field-level quarantine; không loại cả Customer khi `customer_id` hợp lệ.
- Raw source được giữ trong snapshot để audit; Customer Dataset chỉ chứa canonical output.

Chi tiết: [Identity Business Rules](sprint1/vuong020304/identity_business_rules.md).

## 3. Customer Feature Dataset

| Field | Ý nghĩa / công thức tóm tắt | Nguồn | Kiểu JSON | Đơn vị | Không có dữ liệu | Ví dụ |
|---|---|---|---|---|---|---|
| `customer_id` | ID nối về Customer Dataset | Customer Profile | integer | - | Không `null` | `5` |
| `booking_count` | `COUNT(DISTINCT booking.id)` trong Booking Count Scope | Booking | integer | booking | `0` | `3` |
| `total_revenue` | Tổng `Transaction.amount` trong Paid Transaction Scope | Transaction | decimal string | USD | `"0"` | `"320.00"` |
| `avg_spending` | Revenue / số `booking_id` riêng biệt có paid Transaction hợp lệ, làm tròn 2 chữ số `ROUND_HALF_UP` | Booking + Transaction | decimal string | USD | `null` | `"160.00"` |
| `first_booking_date` | `MIN(booking_date)` trong Booking Count Scope | Booking | string `YYYY-MM-DD` | ngày | `null` | `"2026-03-01"` |
| `last_booking_date` | `MAX(booking_date)` trong Booking Count Scope | Booking | string `YYYY-MM-DD` | ngày | `null` | `"2026-07-15"` |
| `days_since_last_booking` | `as_of_date - last_booking_date` | Dẫn xuất | integer | ngày | `null` | `12` |
| `favorite_hotel_id` | Hotel có nhiều `DISTINCT booking.id` completed nhất; hòa chọn `MIN(hotel_id)` | Booking | integer | - | `null` | `10` |
| `favorite_location` | `Hotel.city` của favorite hotel, chỉ trim khoảng trắng | Hotel | string | - | `null` | `"Da Nang"` |
| `as_of_date` | Ngày Việt Nam dùng chốt snapshot | Run metadata | string `YYYY-MM-DD` | ngày | Không `null` | `"2026-07-27"` |
| `data_version` | Phiên bản contract sinh dataset | Run metadata | string | - | Không `null` | `"sprint1"` |

### Scope nghiệp vụ

```text
Booking Count Scope
    = status in {confirmed, completed}
      AND booking_date <= as_of_date

Completed Booking Scope
    = status = completed
      AND booking_date <= as_of_date

Paid Transaction Scope
    = status = paid
      AND created_at < 00:00:00 UTC+07:00 ngày kế tiếp as_of_date
      AND currency = USD
       AND booking_id trỏ tới Booking đã vượt qua referential check, không cancelled
```

Hai scope độc lập: Booking tương lai không thuộc Booking Count Scope có thể
vẫn đóng góp Paid Transaction Scope nếu Transaction được thanh toán trước
cutoff. Vì vậy `booking_count = 0` không có nghĩa Customer chưa từng đặt phòng.

`Transaction.created_at` phải có timezone offset. Datetime không có offset, amount invalid/âm, non-USD, orphan Transaction và Transaction thuộc Booking cancelled bị loại khỏi metric và ghi Data Quality Issue.

### Duplicate và tham chiếu

- Booking/Transaction trùng ID và cùng đóng góp metric: chỉ tính một lần, ghi DQ.
- Booking/Transaction trùng ID nhưng đóng góp metric xung đột: quarantine toàn bộ ID.
- Booking bị quarantine không thể làm parent cho Transaction.
- Booking trỏ Customer không tồn tại: quarantine.
- Booking trỏ Hotel không tồn tại: giữ cho metric, `favorite_location = null`, ghi DQ.
- `Hotel.city` rỗng sau trim: `favorite_location = null`, ghi DQ.

## 4. Ví dụ liên kết

Customer Dataset:

```json
{
  "customer_id": 5,
  "name": "Yuki Tanaka",
  "email": "yuki.tanaka@seed.internal",
  "phone": "0910000005",
  "gender": null,
  "birthday": "1992-09-30",
  "nationality": "Japanese",
  "created_at": "2026-07-23T00:00:00+00:00",
  "updated_at": "2026-07-23T00:00:00+00:00"
}
```

Customer Feature Dataset tại cùng `customer_id`:

```json
{
  "customer_id": 5,
  "booking_count": 0,
  "total_revenue": "0",
  "avg_spending": null,
  "first_booking_date": null,
  "last_booking_date": null,
  "days_since_last_booking": null,
  "favorite_hotel_id": null,
  "favorite_location": null,
  "as_of_date": "2026-07-27",
  "data_version": "sprint1"
}
```

## 5. Nguồn kiểm chứng

- API source contract: [`team-b-api-contract/openapi.yaml`](../team-b-api-contract/openapi.yaml)
- Team A Data Dictionary: [Team A Contract và Data Dictionary](sprint1/vuong020304/team_a_contract_data_dictionary.md)
- Customer Profile schema: [Customer 360 Model](sprint1/vuong020304/customer_360_model.md)
- Business rules: [Business Definition](sprint1/minh/business_definition.md)
- Feature schema: [Customer Feature Dataset Contract](sprint1/minh/feature_dataset_contract.md)
- Data Quality evidence: [Data Quality Report](sprint1/toan/data_quality_report.md)
