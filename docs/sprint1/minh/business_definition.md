# Business Definition Document (KPI Definition)

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Định nghĩa Business Metrics |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương |
| **Trạng thái** | **ĐÃ CHỐT** — implementation và test đã đồng bộ |
| **Phụ thuộc** | [Booking/Transaction Scope](valid_booking_scope.md) · [Total Booking](total_booking.md) · [Total Revenue](total_revenue.md) · [First/Last Booking Date](first_last_booking_date.md) · [Favorite Hotel](favorite_hotel.md) |

Tài liệu này là single source of truth cho Business Metrics Sprint 1.

## 1. Phạm vi dữ liệu

### `as_of_date`

`as_of_date` là **ngày chốt dữ liệu của một lần chạy pipeline**, kiểu `Date`, định dạng `YYYY-MM-DD`, do pipeline gán khi chạy và ghi vào Feature Dataset. Mọi scope và mọi metric trong tài liệu này đều so mốc thời gian theo `as_of_date` của cùng một lần chạy. Dữ liệu phát sinh sau mốc này không được tính vào snapshot.

Hai loại mốc thời gian dùng phép so sánh khác nhau, do kiểu dữ liệu trong contract khác nhau:

| Đối tượng | Field | Kiểu trong contract | Phép so sánh |
|---|---|---|---|
| Booking | `booking_date` | `date` | `booking_date <= as_of_date` |
| Transaction | `created_at` | `datetime` | `created_at < 00:00:00 UTC+07:00` ngày kế tiếp `as_of_date` |

`booking_date` không có phần giờ nên so sánh trực tiếp là đủ. `created_at` có phần giờ nên phải có timezone offset và được chốt theo ngày Việt Nam: cutoff là `00:00:00 UTC+07:00` của ngày kế tiếp `as_of_date`. Datetime không có timezone bị loại và ghi Data Quality Issue.

Ví dụ: `as_of_date = 2026-07-23` có cutoff `2026-07-24T00:00:00+07:00 = 2026-07-23T17:00:00Z`.

### Phạm vi theo từng metric

Không dùng một tập `Valid Booking` chung cho mọi metric.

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

Paid Transaction Scope chỉ áp dụng trên Transaction đã vượt qua validation `amount` (quyết định #11). Transaction trùng `transaction.id` được xử lý theo quyết định #10 trước khi cộng vào metric.

## 2. Business Metrics

| Metric | Nguồn/phạm vi | Công thức | Không có dữ liệu |
|---|---|---|---|
| `booking_count` | Booking Count Scope | `COUNT(DISTINCT booking.id)` | `0` |
| `total_revenue` | Paid Transaction Scope | `SUM(Transaction.amount)` | `0 USD` |
| `first_booking_date` | Booking Count Scope | `MIN(booking_date)` | `null` |
| `last_booking_date` | Booking Count Scope | `MAX(booking_date)` | `null` |
| `favorite_hotel_id` | Completed Booking Scope | Hotel có count lớn nhất; hòa chọn `MIN(hotel_id)` | `null` |

Feature dẫn xuất:

```text
days_since_last_booking
    = as_of_date - last_booking_date

avg_spending
    = ROUND(
        total_revenue
          / COUNT(DISTINCT booking_id có Transaction paid hợp lệ),
        2 chữ số thập phân, ROUND_HALF_UP
      )

favorite_location
    = Hotel.city của favorite_hotel_id
```

Chỉ làm tròn ở **bước cuối cùng**, sau khi chia. Không làm tròn tử số hay mẫu số trước khi chia. `total_revenue` là tổng các `Decimal` nên **không** làm tròn, giữ nguyên giá trị cộng dồn.

`days_since_last_booking` và `avg_spending` trả `null` khi không có mẫu số/ngày phù hợp. `favorite_location` trả `null` khi `favorite_hotel_id` là `null`, khi không ánh xạ được sang dữ liệu Hotel, hoặc khi `Hotel.city` rỗng sau `trim`; hai trường hợp sau ghi Data Quality Issue. Giá trị `favorite_location` được chuẩn hóa theo quyết định #12.

## 3. Quyết định đã chốt

| # | Quyết định | Kết quả |
|---:|---|---|
| 1 | Booking status được đếm | Chỉ `confirmed`, `completed`; loại `pending`, `cancelled` |
| 2 | Nguồn revenue | `Transaction.amount` với status `paid` |
| 3 | Currency Sprint 1 | Chỉ `USD`; không quy đổi tỷ giá |
| 4 | First/Last date | Dùng `booking_date` |
| 5 | Favorite Hotel | Chỉ Booking `completed`, xếp theo count, hòa chọn `MIN(hotel_id)` |
| 6 | Loyalty | Hoãn sang Sprint 2; không đặt threshold Sprint 1 |
| 7 | Transaction hợp lệ | Phải trỏ tới Booking tồn tại, không `cancelled`; orphan/hủy → loại khỏi revenue |
| 8 | Mốc thời gian revenue | `created_at` phải có timezone offset và nhỏ hơn `00:00:00 UTC+07:00` ngày kế tiếp `as_of_date` (ngày Việt Nam); datetime không có timezone bị loại và ghi Data Quality Issue |
| 9 | Mẫu số `avg_spending` | Số `booking_id` phân biệt có ≥1 Transaction `paid` hợp lệ |
| 10 | Transaction trùng `transaction.id` | Trong cùng input snapshot: các record cùng đóng góp metric chỉ tính một lần; các record khác đóng góp metric (lệch `booking_id`, `status`, `amount`, `currency` hoặc `created_at`) thì cách ly toàn bộ `transaction.id`, không tính vào `total_revenue` và `avg_spending`. Cả hai trường hợp ghi Data Quality Issue; không dùng `updated_at` để tự chọn record canonical. **Đếm:** một event cho mỗi `transaction.id` bị ảnh hưởng, không phải một event mỗi bản ghi; số bản ghi bị loại đếm riêng ở `quarantined_transaction_count` |
| 11 | Validation `amount` | Phải parse được `Decimal` và không âm; `amount = 0` hợp lệ và giữ nguyên `0`; không parse được hoặc âm thì loại khỏi metric và ghi Data Quality Issue |
| 12 | Chuẩn hóa `favorite_location` | Sprint 1 chỉ `trim` khoảng trắng; giữ nguyên hoa/thường và dấu tiếng Việt; không gộp biến thể địa danh. `city` rỗng sau `trim` hoặc Hotel không ánh xạ được → `null` + Data Quality Issue. `city = null` không thuộc phạm vi quyết định này: `contracts/hotel.py` khai `city: str` nên bản ghi thiếu `city` bị loại ngay ở tầng parse. Chi tiết tại [Favorite Hotel](favorite_hotel.md); xem xét lại ở Sprint 2 |
| 13 | Booking trùng `booking.id` | Trong cùng input snapshot: các record cùng đóng góp metric được deduplicate; các record khác đóng góp metric (lệch `customer_id`, `hotel_id`, `status`, `booking_date`, `total_amount` hoặc `currency`) thì cách ly toàn bộ `booking.id`. Cả hai trường hợp ghi Data Quality Issue; Booking bị cách ly không thể làm parent cho Transaction. **Đếm:** một event cho mỗi `booking.id` bị ảnh hưởng; số bản ghi bị loại đếm riêng ở `quarantined_booking_count`. **Dây chuyền:** Transaction trỏ tới Booking bị cách ly sinh **thêm** một Data Quality Issue riêng — xem ghi chú bên dưới |
| 14 | Làm tròn `avg_spending` | Làm tròn **2 chữ số thập phân**, chế độ **`ROUND_HALF_UP`**, áp dụng ở bước cuối sau khi chia. `total_revenue` không làm tròn. Chọn `ROUND_HALF_UP` vì đây là quy ước thông thường cho tiền tệ; lưu ý mặc định của Python `Decimal` là `ROUND_HALF_EVEN` nên implementation phải khai báo tường minh |

### Ghi chú quyết định #13 — hiệu ứng dây chuyền

Một `booking.id` bị cách ly sinh **hai** Data Quality Issue chứ không phải một:

```
duplicate_booking_conflicting    booking.id bị cách ly
orphan_transaction_booking       Transaction con mất parent hợp lệ
```

Đây là hành vi đúng — mỗi bản ghi bị loại phải truy nguyên được. Nhưng event thứ hai hiện dùng chung `event_type` với Transaction trỏ `booking_id` thật sự không tồn tại, và lý do ghi *"references a booking_id with no matching Booking record"*. Đọc lên dễ hiểu nhầm là Team A gửi sai, trong khi `booking_id` **có tồn tại**, chỉ vừa bị pipeline cách ly ở bước trước.

Đề xuất Sprint 2: tách `event_type` riêng (ví dụ `parent_booking_quarantined`) để phân biệt *parent không tồn tại* với *parent bị loại ở bước trước*. Sprint 1 giữ nguyên hành vi, chỉ ghi rõ ở đây để người đọc báo cáo không truy nhầm hướng.

## 4. Ví dụ tính thủ công

Giả sử `as_of_date = 27/07/2026`.

Booking của Customer M:

| Booking | Status | Booking date | Hotel |
|---:|---|---|---:|
| 501 | `completed` | 01/03/2026 | 10 |
| 502 | `completed` | 15/05/2026 | 10 |
| 503 | `confirmed` | 15/07/2026 | 5 |
| 504 | `cancelled` | 05/02/2026 | 5 |
| 505 | `pending` | 25/07/2026 | 7 |

Transaction:

| Transaction | Booking | Status | Amount | Currency | Ghi chú |
|---:|---:|---|---:|---|---|
| 901 | 501 | `paid` | 200.00 | USD | Tính |
| 902 | 502 | `paid` | 120.00 | USD | Tính |
| 902 | 502 | `paid` | 120.00 | USD | Trùng `transaction.id`, cùng đóng góp metric → chỉ tính một lần (quyết định #10) |
| 903 | 504 | `refunded` | 50.00 | USD | Không tính; status khác `paid` |

Kết quả:

```text
booking_count           = 3
total_revenue           = 320.00 USD
first_booking_date      = 01/03/2026
last_booking_date       = 15/07/2026
days_since_last_booking = 12
avg_spending            = 320 / 2 = 160.00 USD
favorite_hotel_id       = 10
```

Biến thể để đối chiếu quyết định #10: nếu bản trùng của `transaction.id = 902` ghi `amount = 90.00` thay vì `120.00` thì hai record xung đột đóng góp metric, toàn bộ `transaction.id = 902` bị cách ly và ghi Data Quality Issue:

```text
total_revenue = 200.00 USD
avg_spending  = 200 / 1 = 200.00 USD
```

Ví dụ làm tròn theo quyết định #14: một Customer có `total_revenue = 100.00 USD` trên 3 `booking_id` có Transaction `paid` hợp lệ:

```text
100.00 / 3 = 33.333333...  ->  avg_spending = 33.33 USD

total_revenue giữ nguyên 100.00 USD, không làm tròn
```

Trường hợp `ROUND_HALF_UP` khác kết quả với mặc định của Python: `total_revenue = 5.00` trên 8 booking cho `0.625`, làm tròn ra `0.63` (mặc định `ROUND_HALF_EVEN` sẽ ra `0.62`).

## 5. Câu hỏi nghiệp vụ

| Câu hỏi | Metric trả lời |
|---|---|
| Khách hàng là ai? | Customer Profile (`S1-C360-02`) |
| Có Booking `confirmed`/`completed` được tính đến `as_of_date` không? | `booking_count > 0` |
| Hay đến khách sạn nào? | `favorite_hotel_id`, `favorite_location` |
| Tổng doanh thu thực thu? | `total_revenue` |
| Lần đặt gần nhất? | `last_booking_date`, `days_since_last_booking` |
| Có phải khách hàng thân thiết không? | Hoãn sang Sprint 2 |

## 6. Tình trạng implementation

Booking Count Scope và Paid Transaction Scope độc lập: một Booking tương lai
đã được thanh toán trước cutoff có thể tạo `booking_count = 0` nhưng
`total_revenue > 0`. Vì vậy `booking_count = 0` không có nghĩa Customer chưa
từng đặt phòng.

Implementation hiện dùng `booking_date` cho các metric Booking, tính revenue từ Transaction `paid` hợp lệ và chỉ cho phép Booking đã vượt qua referential check đóng góp vào metric.

## 7. Tiêu chí nghiệm thu

- [x] Mỗi metric có nguồn, công thức và default rõ ràng.
- [x] Booking status được định nghĩa.
- [x] `as_of_date` được định nghĩa kèm kiểu dữ liệu và phép so sánh cho từng loại mốc thời gian.
- [x] `favorite_location` có quy tắc chuẩn hóa tên địa danh.
- [x] `avg_spending` có quy tắc làm tròn và chế độ làm tròn xác định.
- [x] Revenue dùng Transaction `paid` và USD, trỏ Booking hợp lệ, mốc thời gian theo biên UTC+07:00 của ngày Việt Nam.
- [x] First/Last dùng `booking_date`.
- [x] Favorite Hotel chỉ dùng Booking `completed`.
- [x] Có quy tắc xử lý Transaction trùng `transaction.id` và validation `amount`.
- [x] Có ví dụ tính thủ công.
- [x] Lead đã chốt các quyết định nghiệp vụ.
- [x] Implementation và test khớp tài liệu; bằng chứng tại `S1-DATA-04` và `S1-DATA-05`.
