# Customer Feature Dataset Contract (Schema Definition)

| Field | Value |
|---|---|
| **Task** | `S1-ANL-02` — Đặc tả Customer Feature Dataset và công thức |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương (`S1-C360-04`); Nguyễn Khánh Toàn (khả năng tái lập) |
| **Trạng thái** | **ĐÃ DUYỆT** — `S1-ANL-02` hoàn tất |
| **Phụ thuộc** | [Business Definition](business_definition.md) (`S1-ANL-01`) · [Customer 360 Model](../vuong020304/customer_360_model.md) (`S1-C360-02`) |

**Business Definition** là **single source of truth** cho toàn bộ công thức nghiệp vụ. Tài liệu này chỉ đặc tả **schema đầu ra**, **kiểu dữ liệu**, **quy tắc ánh xạ các metric vào dataset** và **các giá trị mặc định**. Mọi thay đổi về công thức phải được cập nhật trong **Business Definition** trước khi phản ánh tại tài liệu này.

---

# 1. Grain và khóa logic

- Mỗi dòng tương ứng với **một `customer_id`** tại **một `as_of_date`** của lần chạy pipeline.
- Mỗi Customer Profile hợp lệ có đúng **một dòng** trong Customer Feature Dataset.
- Customer không có Booking trong Booking Count Scope vẫn có một dòng Feature Dataset (`booking_count = 0`; các metric không xác định trả `NULL`).
- Liên kết với Customer Profile thông qua `customer_id`.

```text
Customer Profile.customer_id
    = Customer Feature Dataset.customer_id
```

## Logical Key

```text
(customer_id, as_of_date)
```

---

# 2. Phạm vi dữ liệu

Dataset kế thừa trực tiếp các scope đã được chốt trong **Business Definition**.

```text
Booking Count Scope
    = status ∈ {confirmed, completed}
      AND booking_date <= as_of_date

Completed Booking Scope
    = status = completed
      AND booking_date <= as_of_date

Paid Transaction Scope
    = status = paid
      AND created_at < 00:00:00 UTC+07:00 ngày kế tiếp as_of_date
      AND currency = USD
      AND booking_id trỏ tới Booking tồn tại, không cancelled
```

Paid Transaction Scope chỉ áp dụng trên Transaction đã vượt qua Data Quality validation:

- `amount` phải parse được thành Decimal và không âm.
- `amount = 0` vẫn hợp lệ.
- Transaction có `amount` không parse được hoặc âm bị loại khỏi metric và ghi nhận Data Quality Issue.
- `Transaction.created_at` phải có timezone offset; datetime không có timezone bị loại khỏi metric và ghi nhận Data Quality Issue.

> **Kiểu dữ liệu `amount`:** `contracts/transaction.py` khai `amount: Decimal`. Pydantic parse trực tiếp giá trị Team A trả về thành `Decimal`; tầng metric cộng trực tiếp `Decimal`, không chuyển qua `float`, để bảo toàn precision.

---

# 3. Schema và công thức

| Feature | Nguồn / Scope | Công thức | Kiểu dữ liệu | Đơn vị | Không có dữ liệu |
|---|---|---|---|---|---|
| `customer_id` | Customer Profile | `Customer.id` (canonical) | Integer | - | Không `NULL` |
| `booking_count` | Booking Count Scope | `COUNT(DISTINCT booking.id)` | Integer | booking | `0` |
| `total_revenue` | Paid Transaction Scope | `SUM(Transaction.amount)` | Decimal (JSON: string) | USD | `"0"` |
| `avg_spending` | Paid Transaction Scope | `total_revenue / COUNT(DISTINCT booking_id có Transaction paid hợp lệ)`, làm tròn 2 chữ số thập phân `ROUND_HALF_UP` (quyết định #14) | Decimal(2) (JSON: string) | USD | `NULL` |
| `first_booking_date` | Booking Count Scope | `MIN(booking_date)` | Date | `YYYY-MM-DD` | `NULL` |
| `last_booking_date` | Booking Count Scope | `MAX(booking_date)` | Date | `YYYY-MM-DD` | `NULL` |
| `days_since_last_booking` | Dẫn xuất | `as_of_date − last_booking_date` | Integer | ngày | `NULL` |
| `favorite_hotel_id` | Completed Booking Scope | `hotel_id` có `COUNT(DISTINCT booking.id)` lớn nhất; đồng hạng chọn `MIN(hotel_id)` | Integer | - | `NULL` |
| `favorite_location` | Dẫn xuất | `Hotel.city` của `favorite_hotel_id`, chuẩn hóa theo quyết định #12 (Sprint 1: chỉ `trim`, giữ dấu và hoa/thường) | String | - | `NULL` |
| `as_of_date` | Run metadata | Ngày chốt dữ liệu của lần chạy pipeline | Date | `YYYY-MM-DD` | Không `NULL` |
| `data_version` | Run metadata | Định danh phiên bản định nghĩa/contract dùng để sinh dataset; kiểu chuỗi, Sprint 1 dùng `"sprint1"` | String | - | Không `NULL` |

---

# 4. Quy tắc `NULL` và giá trị mặc định

- Metric dạng **đếm/tổng** (`booking_count`, `total_revenue`) không có dữ liệu trả **`0`**.
- Metric dạng **giá trị/ngày** (`avg_spending`, `first_booking_date`, `last_booking_date`, `days_since_last_booking`, `favorite_hotel_id`, `favorite_location`) không xác định trả **`NULL`**; không suy diễn giá trị.
- `avg_spending` trả **`NULL`** khi không có `booking_id` nào có Transaction `paid` hợp lệ (không chia cho 0).
- `total_revenue` và `avg_spending` xuất ra JSON dạng **string** (vd. `"320.00"`), không phải số JSON, để bảo toàn precision và khớp cách Team A trả `amount`/`total_amount` (`implementation`: `datasets/export.py`).
- Vì là string, `"0"` và `"0.00"` **không giống nhau** và mang nghĩa khác nhau: `total_revenue = "0"` là **không có** Transaction hợp lệ nào (giá trị mặc định); `total_revenue = "0.00"` là **có** Transaction hợp lệ nhưng tổng bằng `0` — giữ nguyên scale của `amount` đầu vào. Consumer so sánh chuỗi phải xử lý cả hai dạng; muốn so giá trị thì parse về `Decimal` trước.

Mỗi feature chỉ dùng bản ghi thuộc **scope của chính nó**; bản ghi ngoài scope không tham gia tính feature đó:

- Booking `cancelled`/`pending` hoặc `booking_date > as_of_date` → ngoài **Booking Count Scope** → không tham gia `booking_count`, `first_booking_date`, `last_booking_date`.
- Booking không `completed` → ngoài **Completed Booking Scope** → không tham gia `favorite_hotel_id`.
- Transaction `pending`/`failed`/`refunded`, `created_at >= 00:00:00 UTC+07:00 ngày kế tiếp as_of_date`, `currency != USD`, hoặc `booking_id` không trỏ tới Booking hợp lệ (orphan / Booking cha `cancelled`) → ngoài **Paid Transaction Scope** → không tham gia `total_revenue`, `avg_spending`.

> **Độc lập scope:** Booking Count Scope và Paid Transaction Scope không suy
> diễn lẫn nhau. Booking `confirmed`/`completed` có `booking_date > as_of_date`
> không đóng góp `booking_count`, nhưng Transaction `paid` của Booking đó vẫn
> có thể đóng góp `total_revenue` và `avg_spending` nếu Transaction trước cutoff
> và Booking cha tồn tại, không `cancelled`, qua referential check. Do đó
> `booking_count = 0` không đồng nghĩa Customer chưa từng đặt phòng.

Các trường hợp sau được coi là **Data Quality Issue**, phải ghi nhận trong báo cáo Data Quality và **không thay đổi công thức để che lỗi**:

- Trong cùng một input snapshot, nhóm các record theo `booking.id`:
  - Nếu tất cả record tạo ra cùng một đóng góp metric (`customer_id`, `hotel_id`, `status`, `booking_date`, `total_amount`, `currency`), chỉ tính một lần và ghi nhận Data Quality Issue.
  - Nếu các record tạo ra đóng góp metric khác nhau, cách ly toàn bộ `booking.id`; Booking này không tham gia metric và không thể làm parent cho Transaction.
- Trong cùng một input snapshot, nhóm các record theo `transaction.id`:
  - Nếu tất cả record tạo ra cùng một đóng góp metric, chỉ tính một lần và ghi nhận Data Quality Issue.
  - Nếu các record tạo ra đóng góp metric khác nhau do khác `booking_id`, `status`, `amount`, `currency` hoặc `created_at`, cách ly toàn bộ `transaction.id`, không tính vào `total_revenue` hoặc `avg_spending`, và ghi nhận Data Quality Issue.
  - Không dùng `updated_at` để tự chọn record canonical khi Team A chưa xác nhận duplicate là các phiên bản của cùng Transaction.
- `transaction.amount` không parse được hoặc âm.
- Transaction orphan (`booking_id` không trỏ tới Booking tồn tại).
- Transaction có Booking cha ở trạng thái `cancelled`.
- Transaction có currency khác `USD`.
- Transaction có `created_at` không có timezone offset.
- Booking trỏ tới `hotel_id` không có bản ghi Hotel tương ứng (`orphan_booking_hotel`). Booking vẫn tham gia metric; chỉ `favorite_location` bị `NULL`.
- `favorite_hotel_id` không ánh xạ được sang dữ liệu Hotel (`favorite_hotel_unmapped`).
- `Hotel.city` của favorite hotel là `null`, rỗng, hoặc chỉ có khoảng trắng sau khi trim (`favorite_hotel_city_missing`). Ba trường hợp này cùng một vấn đề nghiệp vụ: hotel có tồn tại nhưng không đủ dữ liệu để dẫn xuất `favorite_location`.

> **Một Hotel thiếu sinh hai event ở hai tầng.** Nếu Booking trỏ tới hotel không tồn tại **và** hotel đó là favorite hotel của khách, báo cáo ghi cả `orphan_booking_hotel` (tầng referential — Booking có trỏ tới Hotel có thật không) lẫn `favorite_hotel_unmapped` (tầng feature — `favorite_location` vì sao `NULL`). Đây là hành vi đúng, không phải đếm trùng: hai event trả lời hai câu hỏi khác nhau và có thể xuất hiện độc lập.

**Quy ước đếm:** mỗi loại vấn đề ghi **một event cho mỗi ID bị ảnh hưởng**, không phải một event cho mỗi bản ghi. Số bản ghi bị loại đếm riêng ở `quarantined_booking_count` / `quarantined_transaction_count`. Ví dụ một `transaction.id` trùng hai bản xung đột cho `issue_summary.duplicate_transaction_conflicting = 1` và `quarantined_transaction_count = 2`.

Trong trường hợp không ánh xạ được Hotel:

```text
favorite_location = NULL
```

---

# 5. Nguồn dữ liệu và phụ thuộc implementation

| Nguồn | Sử dụng cho |
|---|---|
| Customer Profile (`S1-C360-02`) | `customer_id`, grain một dòng/khách |
| Booking API | `booking_count`, `first_booking_date`, `last_booking_date`, `favorite_hotel_id` |
| Transaction API | `total_revenue`, `avg_spending` |
| Hotel API | `favorite_location` (`Hotel.city`) |

> **Tình trạng implementation `S1-DATA-04`:**
>
> - `total_revenue` và `avg_spending` lấy từ **Transaction**, **không** lấy từ `Booking.total_amount`.
> - `booking_count` và các metric ngày lọc theo `booking_date`, không dùng `check_in`.
> - Transaction validation chỉ nhận Booking đã vượt qua referential check; Booking bị quarantine không thể đóng góp revenue.
> - `favorite_location` trim `Hotel.city`; city rỗng trả `NULL` và tạo Data Quality Issue.
> - `data_version` do pipeline gán theo phiên bản định nghĩa/contract (Sprint 1 = `"sprint1"`); đổi giá trị khi scope hoặc công thức thay đổi.

---

# 6. Ví dụ một dòng dữ liệu

Dựa trên ví dụ Customer M trong **Business Definition** (`as_of_date = 2026-07-27`, `data_version = sprint1`):

```json
{
  "customer_id": 1,
  "booking_count": 3,
  "total_revenue": "320.00",
  "avg_spending": "160.00",
  "first_booking_date": "2026-03-01",
  "last_booking_date": "2026-07-15",
  "days_since_last_booking": 12,
  "favorite_hotel_id": 10,
  "favorite_location": "Da Nang",
  "as_of_date": "2026-07-27",
  "data_version": "sprint1"
}
```

Customer chưa có Booking:

```json
{
  "customer_id": 2,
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

## Boundary — các trường hợp loại trừ

Bảng sau mô tả cách xử lý các trường hợp biên trước khi tính `total_revenue` và `avg_spending`. Duplicate cùng đóng góp metric chỉ loại phần lặp; duplicate xung đột hoặc dữ liệu không hợp lệ bị loại khỏi metric. Transaction có `created_at` sau mốc chốt chỉ bị **loại khỏi snapshot**, không phải lỗi dữ liệu:

| Trường hợp | Lý do | Xử lý |
|---|---|---|
| `transaction.id` trùng, cùng đóng góp metric | Duplicate trong cùng snapshot | Chỉ tính một lần; ghi Data Quality Issue |
| `transaction.id` trùng, khác đóng góp metric | Xung đột `booking_id`, `status`, `amount`, `currency` hoặc `created_at` | Cách ly toàn bộ ID; ghi Data Quality Issue |
| `booking_id` không tồn tại trong Booking | Orphan | Data Quality Issue |
| Booking cha ở trạng thái `cancelled` | Ngoài Paid Transaction Scope | Data Quality Issue |
| `currency = "VND"` | Khác USD | Data Quality Issue |
| `amount` âm hoặc không parse được | Giá trị không hợp lệ | Data Quality Issue |
| `created_at >= 00:00:00 UTC+07:00 ngày kế tiếp as_of_date` | Sau mốc chốt theo ngày Việt Nam | Loại khỏi snapshot (không phải Data Quality) |

---

# 7. Tiêu chí nghiệm thu

- [x] Đặc tả đầy đủ schema Customer Feature Dataset.
- [x] Grain và Logical Key được xác định.
- [x] Mỗi feature có nguồn dữ liệu, scope, công thức, kiểu dữ liệu, đơn vị và giá trị mặc định.
- [x] Quy tắc xử lý `NULL` và Data Quality Issue được xác định.
- [x] Kế thừa đầy đủ Business Definition đã được phê duyệt.
- [x] Có ví dụ một dòng dữ liệu hoàn chỉnh.
- [x] Có ví dụ boundary cho transaction trùng, orphan, Booking cha bị hủy và non-USD.
- [x] Lead (`S1-C360-04`) phê duyệt contract.

## Gate triển khai

- [x] Data Engineer xác nhận dataset có thể tái lập từ dữ liệu đã làm sạch; bằng chứng tại `S1-DATA-04` và `S1-DATA-05`.
- [x] Implementation và test khớp với contract trước khi phát hành; toàn bộ test suite hiện tại đạt.
