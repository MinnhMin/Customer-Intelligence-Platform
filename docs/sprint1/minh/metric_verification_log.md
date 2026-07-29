# Nhật ký kiểm tra metric

| Field | Value |
|---|---|
| **Task** | `S1-ANL-03` — Kiểm tra metric bằng customer đại diện |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương (nghiệp vụ) · Nguyễn Khánh Toàn (tái lập) |
| **Trạng thái** | **ĐANG LÀM** — bước 2 (tính tay), chưa chạy pipeline |

Cột **Kỳ vọng** tính tay chỉ từ tài liệu, trước khi chạy pipeline. Cột **Thực tế** điền ở bước 3.

---

# Phần 1 — Công thức

## 1.1 Ba phạm vi lọc

Mọi feature đều đọc từ một trong ba phạm vi. Lọc phạm vi **một lần**, rồi mọi feature dùng lại kết quả đó.

**Booking Count Scope** — dùng cho `booking_count`, `first_booking_date`, `last_booking_date`:

```
Booking Count Scope = các Booking thỏa CẢ HAI:
    status ∈ {confirmed, completed}
    booking_date ≤ as_of_date
```

**Completed Booking Scope** — dùng cho `favorite_hotel_id`:

```
Completed Booking Scope = các Booking thỏa CẢ HAI:
    status = completed
    booking_date ≤ as_of_date
```

**Paid Transaction Scope** — dùng cho `total_revenue`, `avg_spending`:

```
Paid Transaction Scope = các Transaction thỏa TẤT CẢ:
    status = paid
    currency = USD
    created_at < cutoff
    booking_id trỏ tới Booking tồn tại, không cancelled, không bị cách ly

    cutoff = 00:00:00 UTC+07:00 của ngày kế tiếp as_of_date

Chỉ xét Transaction đã qua validation:
    amount parse được thành Decimal và ≥ 0   (amount = 0 hợp lệ)
    created_at có timezone offset
```

> **Quan hệ:** Completed Booking Scope luôn là **tập con** của Booking Count Scope. Booking `confirmed` nằm trong Booking Count Scope nhưng **không** nằm trong Completed Booking Scope.

## 1.2 Tám công thức

```
booking_count           = COUNT(DISTINCT booking.id)  trên Booking Count Scope
                          không có → 0

first_booking_date      = MIN(booking_date)           trên Booking Count Scope
                          không có → null

last_booking_date       = MAX(booking_date)           trên Booking Count Scope
                          không có → null

days_since_last_booking = as_of_date − last_booking_date
                          không có last → null

total_revenue           = SUM(amount)                 trên Paid Transaction Scope
                          không có → "0"

avg_spending            = total_revenue ÷ COUNT(DISTINCT booking_id)
                                                      trên Paid Transaction Scope
                          rồi ROUND(2 chữ số, ROUND_HALF_UP)
                          mẫu số = 0 → null

favorite_hotel_id       = hotel_id có COUNT(DISTINCT booking.id) lớn nhất
                                                      trên Completed Booking Scope
                          hòa → MIN(hotel_id)
                          không có → null

favorite_location       = trim(Hotel.city của favorite_hotel_id)
                          rỗng sau trim / hotel không ánh xạ / favorite null → null
```

## 1.3 Quy tắc đếm Data Quality event

Dòng bị loại khỏi phạm vi thì hỏi: **lỗi dữ liệu** hay **ngoài snapshot**?

| Lý do bị loại | DQ event? | Quyết định |
|---|:---:|---|
| Booking `pending` / `cancelled` | Không | #1 — trạng thái bình thường |
| Booking `confirmed` (với favorite hotel) | Không | #5 — ngoài phạm vi |
| Transaction `pending` / `failed` / `refunded` | Không | #2 |
| Transaction `created_at ≥ cutoff` | **Không** | #8 — ngoài snapshot |
| Transaction `currency ≠ USD` | **Có** | #3 |
| Transaction `amount` âm / không parse được | **Có** | #11 |
| Transaction `created_at` thiếu timezone offset | **Có** | #8 |
| Transaction orphan / Booking cha `cancelled` | **Có** | #7 |
| Trùng `transaction.id` — dedupe hoặc cách ly | **Có** | #10 |
| Trùng `booking.id` — dedupe hoặc cách ly | **Có** | #13 |
| `Hotel.city` rỗng sau trim | **Có** | #12 |
| `favorite_hotel_id` không ánh xạ được Hotel | **Có** | #12 |

Hai dòng ngược nhau là chỗ dễ sai nhất: cùng là vấn đề thời gian, `created_at` sau cutoff **không** phải lỗi, còn thiếu timezone offset **là** lỗi.

## 1.4 Quy ước bộ dữ liệu

- `as_of_date = 2026-07-23` cho mọi case → **cutoff = `2026-07-24T00:00:00+07:00` = `2026-07-23T17:00:00Z`**
- Hotel dùng lại: `10` = `"Da Nang"` · `5` = `"Ha Noi"`
- Transaction không ghi `created_at` thì mặc định `2026-05-02T10:00:00+07:00` (hợp lệ, trước cutoff)
- Mọi dòng có `as_of_date = 2026-07-23`, `data_version = "sprint1"` — không lặp lại trong từng bảng

Ba khoảng ngày dùng lại:

| `last_booking_date` | Phép trừ | `days_since_last_booking` |
|---|---|---|
| `2026-05-01` | `07-23 − 05-01` | `83` |
| `2026-06-10` | `07-23 − 06-10` | `43` |
| `2026-07-20` | `07-23 − 07-20` | `3` |

---

# Phần 2 — Nhóm A · 5 case bắt buộc theo backlog

## Case 1 — Customer không có booking

**Input:** customer `1` · hotel `10` · không Booking · không Transaction

**Lọc phạm vi:**

```
Booking Count Scope      = {}
Completed Booking Scope  = {}
Paid Transaction Scope   = {}
```

**Áp công thức:**

```
booking_count           = COUNT{} = 0            (mặc định của metric đếm)
first_booking_date      = MIN{}  → null
last_booking_date       = MAX{}  → null
days_since_last_booking = không có last → null
total_revenue           = SUM{}  → "0"           (mặc định của metric tổng)
avg_spending            = mẫu số = 0 → null      (không chia cho 0)
favorite_hotel_id       = không có booking completed → null
favorite_location       = favorite_hotel_id null → null
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `0` | | |
| `total_revenue` | `"0"` | | |
| `avg_spending` | `null` | | |
| `first_booking_date` | `null` | | |
| `last_booking_date` | `null` | | |
| `days_since_last_booking` | `null` | | |
| `favorite_hotel_id` | `null` | | |
| `favorite_location` | `null` | | |
| **Số dòng dataset** | `1` | | |
| **DQ event** | `0` | | |

**Điểm mấu chốt:** khách không có booking **vẫn phải có một dòng** trong dataset. Và `total_revenue = "0"` nhưng `avg_spending = null` — hai mặc định khác nhau, vì `0` là kết quả cộng hợp lệ còn phép chia thì không tồn tại.

## Case 2 — Có một booking

**Input:** customer `1` · hotel `10` = `"Da Nang"`

| Booking | Status | Booking date | Hotel |
|---:|---|---|---:|
| 801 | `completed` | 2026-05-01 | 10 |

| Transaction | Booking | Status | Amount | Currency |
|---:|---:|---|---:|---|
| 901 | 801 | `paid` | 50.00 | USD |

**Lọc phạm vi:**

```
Booking Count Scope      = {801}       801 completed ✓, 05-01 ≤ 07-23 ✓
Completed Booking Scope  = {801}       801 completed ✓
Paid Transaction Scope   = {901}       paid ✓ USD ✓ trước cutoff ✓ parent 801 hợp lệ ✓
```

**Áp công thức:**

```
booking_count           = COUNT{801} = 1
first_booking_date      = MIN{2026-05-01} = 2026-05-01
last_booking_date       = MAX{2026-05-01} = 2026-05-01
days_since_last_booking = 2026-07-23 − 2026-05-01 = 83
total_revenue           = SUM{50.00} = 50.00
avg_spending            = 50.00 ÷ COUNT(DISTINCT booking_id{801})
                        = 50.00 ÷ 1 = 50.00 → ROUND → "50.00"
favorite_hotel_id       = trên {801}: hotel 10 có 1 → 10
favorite_location       = trim("Da Nang") = "Da Nang"
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `1` | | |
| `total_revenue` | `"50.00"` | | |
| `avg_spending` | `"50.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-05-01` | | |
| `days_since_last_booking` | `83` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | `0` | | |

## Case 3 — Có nhiều booking

**Input:** customer `1` · hotel `10` = `"Da Nang"`, hotel `5` = `"Ha Noi"`

| Booking | Status | Booking date | Hotel |
|---:|---|---|---:|
| 801 | `completed` | 2026-05-01 | 10 |
| 802 | `completed` | 2026-06-10 | 10 |
| 803 | `confirmed` | 2026-07-20 | 5 |

| Transaction | Booking | Status | Amount | Currency |
|---:|---:|---|---:|---|
| 901 | 801 | `paid` | 60.00 | USD |
| 902 | 802 | `paid` | 30.00 | USD |
| 903 | 803 | `paid` | 30.00 | USD |

**Lọc phạm vi:**

```
Booking Count Scope      = {801, 802, 803}    cả 3 đều confirmed/completed và ≤ 07-23
Completed Booking Scope  = {801, 802}         803 là confirmed → LOẠI
Paid Transaction Scope   = {901, 902, 903}    cả 3 hợp lệ
```

**Áp công thức:**

```
booking_count           = COUNT{801, 802, 803} = 3
first_booking_date      = MIN{05-01, 06-10, 07-20} = 2026-05-01
last_booking_date       = MAX{05-01, 06-10, 07-20} = 2026-07-20
days_since_last_booking = 2026-07-23 − 2026-07-20 = 3
total_revenue           = SUM{60.00, 30.00, 30.00} = 120.00
avg_spending            = 120.00 ÷ COUNT(DISTINCT booking_id{801, 802, 803})
                        = 120.00 ÷ 3 = 40.00 → "40.00"
favorite_hotel_id       = trên {801, 802}: hotel 10 có 2, hotel 5 có 0
                        = 10   (thắng bằng COUNT, không phải bằng tie-break)
favorite_location       = trim("Da Nang") = "Da Nang"
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `3` | | |
| `total_revenue` | `"120.00"` | | |
| `avg_spending` | `"40.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-07-20` | | |
| `days_since_last_booking` | `3` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | `0` | | |

**Điểm mấu chốt:** booking `803` (`confirmed`) **có** trong Booking Count Scope nên vẫn đẩy `last_booking_date` lên `2026-07-20` và vẫn vào mẫu số `avg_spending`, nhưng **không** vào Completed Booking Scope nên không tính cho favorite hotel. Đây là case duy nhất trong nhóm A tách rõ hai phạm vi này.

Cố ý cho hotel `10` thắng **2-0 bằng số đếm** để không lẫn với cơ chế tie-break — nhánh hòa đã có case 5 lo.

## Case 4 — Có booking `cancelled`

**Input:** customer `1` · hotel `10` = `"Da Nang"`

| Booking | Status | Booking date | Hotel |
|---:|---|---|---:|
| 801 | `completed` | 2026-05-01 | 10 |
| 804 | `cancelled` | 2026-06-01 | 10 |

| Transaction | Booking | Status | Amount | Currency |
|---:|---:|---|---:|---|
| 901 | 801 | `paid` | 50.00 | USD |
| 904 | 804 | `paid` | 70.00 | USD |

**Lọc phạm vi:**

```
Booking Count Scope      = {801}       804 cancelled → LOẠI (không DQ, #1)
Completed Booking Scope  = {801}       804 cancelled → LOẠI
Paid Transaction Scope   = {901}       904 có parent 804 cancelled → LOẠI + DQ (#7)
```

**Áp công thức:**

```
booking_count           = COUNT{801} = 1
first_booking_date      = MIN{2026-05-01} = 2026-05-01
last_booking_date       = MAX{2026-05-01} = 2026-05-01
days_since_last_booking = 2026-07-23 − 2026-05-01 = 83
total_revenue           = SUM{50.00} = 50.00        (70.00 KHÔNG cộng)
avg_spending            = 50.00 ÷ COUNT(DISTINCT{801}) = 50.00 → "50.00"
favorite_hotel_id       = trên {801}: hotel 10 có 1 → 10
favorite_location       = trim("Da Nang") = "Da Nang"
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `1` | | |
| `total_revenue` | `"50.00"` | | |
| `avg_spending` | `"50.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-05-01` | | |
| `days_since_last_booking` | `83` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | `1` — Transaction `904` có Booking cha `cancelled` | | |

**Điểm mấu chốt:** cùng một case có **hai dòng bị loại nhưng chỉ một sinh DQ event**. Booking `804` bị loại vì `cancelled` là trạng thái bình thường → không phải lỗi. Transaction `904` bị loại vì trỏ tới booking đã hủy → **là** lỗi dữ liệu theo #7, vì tiền đã thu trên một booking không còn hiệu lực.

## Case 5 — Đồng hạng Favorite Hotel

**Input:** customer `1` · hotel `10` = `"Da Nang"`, hotel `5` = `"Ha Noi"` · không có Transaction

| Booking | Status | Booking date | Hotel |
|---:|---|---|---:|
| 801 | `completed` | 2026-05-01 | 10 |
| 802 | `completed` | 2026-06-10 | 5 |

**Lọc phạm vi:**

```
Booking Count Scope      = {801, 802}
Completed Booking Scope  = {801, 802}
Paid Transaction Scope   = {}            không có Transaction nào
```

**Áp công thức:**

```
booking_count           = COUNT{801, 802} = 2
first_booking_date      = MIN{05-01, 06-10} = 2026-05-01
last_booking_date       = MAX{05-01, 06-10} = 2026-06-10
days_since_last_booking = 2026-07-23 − 2026-06-10 = 43
total_revenue           = SUM{} → "0"
avg_spending            = mẫu số = 0 → null
favorite_hotel_id       = trên {801, 802}: hotel 10 có 1, hotel 5 có 1 → HÒA
                        → MIN(hotel_id) = MIN{10, 5} = 5
favorite_location       = trim("Ha Noi") = "Ha Noi"
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `2` | | |
| `total_revenue` | `"0"` | | |
| `avg_spending` | `null` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-06-10` | | |
| `days_since_last_booking` | `43` | | |
| `favorite_hotel_id` | `5` | | |
| `favorite_location` | `"Ha Noi"` | | |
| **DQ event** | `0` | | |

**Điểm mấu chốt:** tie-break lấy `MIN(hotel_id)` = `5`, **không** phải hotel của booking gần nhất và **không** phải hotel xuất hiện trước trong dữ liệu. Quy tắc này tồn tại để kết quả **tất định** — chạy lại bao nhiêu lần cũng ra `5`, không phụ thuộc thứ tự đọc bản ghi.

Case này cũng lặp lại điểm của case 1 nhưng trong hoàn cảnh khác: có booking mà không có Transaction → `total_revenue = "0"` còn `avg_spending = null`.

---

# Phần 3 — Nhóm B · mở rộng theo quyết định #3, #7–#14

## Case 6 — Transaction non-USD

**Input:** customer `1` · hotel `10` · Booking `801` `completed` 2026-05-01 hotel `10`

| Transaction | Booking | Status | Amount | Currency |
|---:|---:|---|---:|---|
| 901 | 801 | `paid` | 50.00 | USD |
| 905 | 801 | `paid` | 1000000 | VND |

**Lọc phạm vi:**

```
Booking Count Scope      = {801}
Completed Booking Scope  = {801}
Paid Transaction Scope   = {901}       905 currency = VND → LOẠI + DQ (#3)
```

**Áp công thức:**

```
total_revenue = SUM{50.00} = 50.00     (1000000 VND KHÔNG quy đổi, KHÔNG cộng)
avg_spending  = 50.00 ÷ COUNT(DISTINCT{801}) = 50.00 → "50.00"
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `1` | | |
| `total_revenue` | `"50.00"` | | |
| `avg_spending` | `"50.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-05-01` | | |
| `days_since_last_booking` | `83` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | `1` — Transaction `905` currency khác USD | | |

**Điểm mấu chốt:** quyết định #3 — Sprint 1 **không có tỷ giá**. Giá trị `1000000` bị bỏ hoàn toàn, không quy ra USD, không cộng phần nào. Nếu chạy ra `total_revenue` lớn hơn `50.00` thì code đang tự quy đổi — sai nghiêm trọng vì tỷ giá chưa được chốt.

## Case 7 — Trùng `transaction.id`, cùng đóng góp metric

**Input:** customer `1` · hotel `10`

| Booking | Status | Booking date | Hotel |
|---:|---|---|---:|
| 801 | `completed` | 2026-05-01 | 10 |
| 802 | `completed` | 2026-06-10 | 10 |

| Transaction | Booking | Status | Amount | Currency | Ghi chú |
|---:|---:|---|---:|---|---|
| 901 | 801 | `paid` | 50.00 | USD | |
| 902 | 802 | `paid` | 30.00 | USD | |
| 902 | 802 | `paid` | 30.00 | USD | Trùng ID, **giống hệt** 5 field đóng góp metric |

**So sánh hai bản `902`** theo quyết định #10 — `booking_id`, `status`, `amount`, `currency`, `created_at`:

```
bản 1: (802, paid, 30.00, USD, 2026-05-02T10:00+07:00)
bản 2: (802, paid, 30.00, USD, 2026-05-02T10:00+07:00)
                    → GIỐNG NHAU → dedupe, tính 1 lần + DQ
```

**Lọc phạm vi:**

```
Booking Count Scope      = {801, 802}
Completed Booking Scope  = {801, 802}
Paid Transaction Scope   = {901, 902}     902 chỉ tính một lần
```

**Áp công thức:**

```
total_revenue = SUM{50.00, 30.00} = 80.00        (KHÔNG phải 110.00)
avg_spending  = 80.00 ÷ COUNT(DISTINCT booking_id{801, 802})
              = 80.00 ÷ 2 = 40.00 → "40.00"
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `2` | | |
| `total_revenue` | `"80.00"` | | |
| `avg_spending` | `"40.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-06-10` | | |
| `days_since_last_booking` | `43` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | `1` — dedupe `transaction.id = 902` | | |

**Điểm mấu chốt:** dedupe rồi **vẫn phải ghi DQ event**. Dữ liệu ra đúng không có nghĩa là dữ liệu vào sạch — nếu im lặng thì lỗi ở nguồn Team A không bao giờ được phát hiện.

## Case 8 — Trùng `transaction.id`, xung đột đóng góp metric

**Input:** giống case 7, chỉ khác bản trùng của `902` ghi `amount = 90.00`

| Transaction | Booking | Status | Amount | Currency | Ghi chú |
|---:|---:|---|---:|---|---|
| 901 | 801 | `paid` | 50.00 | USD | |
| 902 | 802 | `paid` | 30.00 | USD | |
| 902 | 802 | `paid` | **90.00** | USD | Trùng ID, **lệch** `amount` |

**So sánh hai bản `902`:**

```
bản 1: (802, paid, 30.00, USD, …)
bản 2: (802, paid, 90.00, USD, …)
                    ↑ LỆCH → cách ly TOÀN BỘ transaction.id = 902 + DQ
                      không dùng updated_at để tự chọn bản đúng
```

**Lọc phạm vi:**

```
Booking Count Scope      = {801, 802}
Completed Booking Scope  = {801, 802}
Paid Transaction Scope   = {901}          cả hai bản 902 đều bị loại
```

**Áp công thức:**

```
total_revenue = SUM{50.00} = 50.00
avg_spending  = 50.00 ÷ COUNT(DISTINCT booking_id{801}) = 50.00 → "50.00"
                                              ↑ 802 biến mất khỏi mẫu số
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `2` | | |
| `total_revenue` | `"50.00"` | | |
| `avg_spending` | `"50.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-06-10` | | |
| `days_since_last_booking` | `43` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | ≥ `1` — cách ly `transaction.id = 902` · xem **Q1** | | |

**Điểm mấu chốt:** so case 7, input chỉ lệch một con số nhưng `avg_spending` đổi từ `40.00` sang `50.00`. Vì cách ly làm **mất cả tử số lẫn mẫu số** — booking `802` không còn Transaction hợp lệ nào nên rời khỏi tập chia.

`booking_count` vẫn là `2`: booking `802` không hề bị cách ly, chỉ Transaction của nó bị. Hai tầng dữ liệu độc lập nhau.

## Case 9 — `amount = 0` và `amount` âm

**Input:** customer `1` · hotel `10`

| Booking | Status | Booking date | Hotel |
|---:|---|---|---:|
| 801 | `completed` | 2026-05-01 | 10 |
| 802 | `completed` | 2026-06-10 | 10 |

| Transaction | Booking | Status | Amount | Currency |
|---:|---:|---|---:|---|
| 901 | 801 | `paid` | 0.00 | USD |
| 906 | 802 | `paid` | −25.00 | USD |

**Validation trước khi lọc phạm vi** (quyết định #11):

```
901: amount = 0.00  → parse được, ≥ 0  → HỢP LỆ, giữ nguyên 0
906: amount = −25.00 → parse được, < 0 → LOẠI + DQ
```

**Lọc phạm vi:**

```
Booking Count Scope      = {801, 802}
Completed Booking Scope  = {801, 802}
Paid Transaction Scope   = {901}          901 hợp lệ dù amount = 0
```

**Áp công thức:**

```
total_revenue = SUM{0.00} = 0.00
avg_spending  = 0.00 ÷ COUNT(DISTINCT booking_id{801})
              = 0.00 ÷ 1 = 0.00 → "0.00"
                    ↑ mẫu số là 1, KHÔNG phải 0 → không rơi vào nhánh null
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `2` | | |
| `total_revenue` | `"0.00"` — xem **Q2** | | |
| `avg_spending` | `"0.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-06-10` | | |
| `days_since_last_booking` | `43` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | `1` — Transaction `906` amount âm | | |

**Điểm mấu chốt:** đây là case dễ sai nhất nhóm B. `amount = 0` là **giao dịch hợp lệ** (khách dùng voucher toàn phần chẳng hạn), nên booking `801` **vẫn vào mẫu số** và `avg_spending = "0.00"`.

Sai thường gặp là coi `0` như "không có giao dịch" rồi trả `avg_spending = null`. Hai kết quả này mang ý nghĩa nghiệp vụ khác hẳn: `"0.00"` là *đã chi 0 đồng*, `null` là *chưa từng chi*.

## Case 10 — Transaction orphan

**Input:** customer `1` · hotel `10` · Booking `801` `completed` 2026-05-01 hotel `10` · **không có** booking `999`

| Transaction | Booking | Status | Amount | Currency |
|---:|---:|---|---:|---|
| 901 | 801 | `paid` | 50.00 | USD |
| 907 | 999 | `paid` | 40.00 | USD |

**Lọc phạm vi:**

```
Booking Count Scope      = {801}
Completed Booking Scope  = {801}
Paid Transaction Scope   = {901}       907 → booking 999 không tồn tại → LOẠI + DQ (#7)
```

**Áp công thức:**

```
total_revenue = SUM{50.00} = 50.00
avg_spending  = 50.00 ÷ COUNT(DISTINCT{801}) = 50.00 → "50.00"
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `1` | | |
| `total_revenue` | `"50.00"` | | |
| `avg_spending` | `"50.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-05-01` | | |
| `days_since_last_booking` | `83` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | `1` — Transaction `907` orphan | | |

**Điểm mấu chốt:** Transaction orphan không gắn được vào Customer nào (đường đi `Transaction → Booking → Customer` đứt ở giữa) nên **tự nó đã không ảnh hưởng feature nào**. Giá trị kiểm tra của case này **nằm hoàn toàn ở cột DQ event**.

Nếu pipeline bỏ qua im lặng thì `40.00` tiền thật biến mất khỏi mọi báo cáo mà không ai biết — đúng loại lỗi mà Data Quality Report sinh ra để bắt.

## Case 11 — Sát biên `UTC+07:00`

**Input:** customer `1` · hotel `10`

| Booking | Status | Booking date | Hotel |
|---:|---|---|---:|
| 801 | `completed` | 2026-05-01 | 10 |
| 802 | `completed` | 2026-06-10 | 10 |

| Transaction | Booking | Status | Amount | `created_at` |
|---:|---:|---|---:|---|
| 908 | 801 | `paid` | 50.00 | `2026-07-23T16:59:59Z` |
| 909 | 802 | `paid` | 70.00 | `2026-07-23T17:00:00Z` |

**So với cutoff:**

```
cutoff = 2026-07-24T00:00:00+07:00 = 2026-07-23T17:00:00Z

908: 16:59:59Z <  17:00:00Z  → TRONG snapshot  ✓
909: 17:00:00Z <  17:00:00Z  → SAI            → NGOÀI snapshot
                 ↑ phép so sánh là "<" chứ không phải "≤"
```

**Lọc phạm vi:**

```
Booking Count Scope      = {801, 802}
Completed Booking Scope  = {801, 802}
Paid Transaction Scope   = {908}       909 ngoài snapshot → LOẠI, KHÔNG DQ
```

**Áp công thức:**

```
total_revenue = SUM{50.00} = 50.00
avg_spending  = 50.00 ÷ COUNT(DISTINCT booking_id{801}) = 50.00 → "50.00"
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `2` | | |
| `total_revenue` | `"50.00"` | | |
| `avg_spending` | `"50.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-06-10` | | |
| `days_since_last_booking` | `43` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | **`0`** | | |

**Điểm mấu chốt:** `DQ event = 0` là khẳng định quan trọng nhất của case này, quan trọng hơn cả cột `total_revenue`.

Transaction `909` là dữ liệu **hoàn toàn hợp lệ**, chỉ là phát sinh sau mốc chốt — nó sẽ được tính vào snapshot ngày hôm sau. Nếu code coi đây là lỗi thì mỗi lần chạy pipeline sẽ báo động giả một loạt, và Data Quality Report mất giá trị vì nhiễu.

## Case 12 — `created_at` thiếu timezone offset

**Input:** customer `1` · hotel `10` · Booking `801` `completed` 2026-05-01 hotel `10`

| Transaction | Booking | Status | Amount | `created_at` |
|---:|---:|---|---:|---|
| 901 | 801 | `paid` | 50.00 | `2026-05-02T10:00:00+07:00` |
| 910 | 801 | `paid` | 30.00 | `2026-05-02T10:00:00` ← **không offset** |

**Validation** (quyết định #8 vế hai):

```
901: có "+07:00" → so sánh được với cutoff → HỢP LỆ
910: không offset → KHÔNG so sánh được    → LOẠI + DQ
     (không tự giả định là UTC hay giờ VN — "không suy diễn giá trị")
```

**Lọc phạm vi:**

```
Paid Transaction Scope = {901}
```

**Áp công thức:**

```
total_revenue = SUM{50.00} = 50.00
avg_spending  = 50.00 ÷ COUNT(DISTINCT{801}) = 50.00 → "50.00"
                    ↑ 801 vẫn trong mẫu số nhờ Transaction 901 hợp lệ
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `1` | | |
| `total_revenue` | `"50.00"` | | |
| `avg_spending` | `"50.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-05-01` | | |
| `days_since_last_booking` | `83` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | `1` — Transaction `910` thiếu timezone offset | | |

**Điểm mấu chốt:** đặt cạnh case 11 để thấy hai vấn đề thời gian nhưng **ngược nhau về bản chất**.

| | Case 11 | Case 12 |
|---|---|---|
| Dữ liệu | Hợp lệ, chỉ sau mốc chốt | Không đọc được |
| Xử lý | Loại khỏi snapshot | Loại khỏi metric |
| DQ event | **Không** | **Có** |
| Lần chạy sau | Sẽ được tính | Vẫn hỏng cho tới khi Team A sửa |

## Case 13 — `Hotel.city` rỗng và Hotel không ánh xạ

Dùng **3 customer** để phủ cả ba nhánh của quyết định #12 trong một lần chạy. Không có Transaction.

**Hotel:**

| id | city | Ghi chú |
|---:|---|---|
| 10 | `"   "` | Chỉ khoảng trắng |
| 5 | `" Ha Noi "` | Có khoảng trắng thừa hai đầu |
| 7 | — | **Không có** trong danh sách Hotel |

| Booking | Customer | Status | Booking date | Hotel |
|---:|---:|---|---|---:|
| 801 | 1 | `completed` | 2026-05-01 | 10 |
| 811 | 2 | `completed` | 2026-05-01 | 7 |
| 821 | 3 | `completed` | 2026-05-01 | 5 |

**Áp công thức cho `favorite_location`:**

```
Customer 1: favorite_hotel_id = 10
            trim("   ") = ""  → rỗng → favorite_location = null + DQ

Customer 2: favorite_hotel_id = 7      ← GIỮ NGUYÊN, không null
            hotel 7 không ánh xạ được → favorite_location = null + DQ

Customer 3: favorite_hotel_id = 5
            trim(" Ha Noi ") = "Ha Noi" → favorite_location = "Ha Noi", KHÔNG DQ
```

| Customer | `favorite_hotel_id` kỳ vọng | `favorite_location` kỳ vọng | Thực tế | Khớp |
|---:|---|---|---|---|
| 1 | `10` | `null` | | |
| 2 | `7` | `null` | | |
| 3 | `5` | `"Ha Noi"` | | |

Cả ba customer giống nhau ở phần còn lại:

```
booking_count = 1 · total_revenue = "0" · avg_spending = null
first = last = 2026-05-01 · days_since_last_booking = 83
```

| | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| **DQ event** | `2` — customer `1` city rỗng, customer `2` hotel không ánh xạ | | |

**Điểm mấu chốt:** customer `2` là chỗ dễ sai nhất — `favorite_hotel_id` **vẫn giữ giá trị `7`**, chỉ `favorite_location` bị `null`. Vì booking nói rõ khách ở hotel `7`; việc thiếu bản ghi Hotel là lỗi ở bảng Hotel, không phải lý do xóa thông tin đã biết chắc.

Customer `3` chứng minh trim là thao tác **duy nhất** được phép: `" Ha Noi "` → `"Ha Noi"`, không đổi hoa/thường, không bỏ dấu, không gộp biến thể — và **không** sinh DQ event, vì khoảng trắng thừa là chuyện bình thường chứ không phải lỗi.

## Case 14 — Trùng `booking.id`, cùng đóng góp metric

**Input:** customer `1` · hotel `10`

| Booking | Customer | Hotel | Status | Booking date | Total amount | Ghi chú |
|---:|---:|---:|---|---|---:|---|
| 801 | 1 | 10 | `completed` | 2026-05-01 | 100.00 | |
| 801 | 1 | 10 | `completed` | 2026-05-01 | 100.00 | Trùng ID, **giống hệt** |
| 802 | 1 | 10 | `completed` | 2026-06-10 | 80.00 | |

| Transaction | Booking | Status | Amount | Currency |
|---:|---:|---|---:|---|
| 901 | 801 | `paid` | 50.00 | USD |

**So sánh hai bản `801`** theo quyết định #13 — `customer_id`, `hotel_id`, `status`, `booking_date`, `total_amount`, `currency`:

```
bản 1: (1, 10, completed, 2026-05-01, 100.00, USD)
bản 2: (1, 10, completed, 2026-05-01, 100.00, USD)
                    → GIỐNG NHAU → dedupe, giữ 1 bản + DQ
                    → booking 801 VẪN hợp lệ, vẫn làm parent được
```

**Lọc phạm vi:**

```
Booking Count Scope      = {801, 802}      801 chỉ đếm một lần
Completed Booking Scope  = {801, 802}
Paid Transaction Scope   = {901}           parent 801 hợp lệ ✓
```

**Áp công thức:**

```
booking_count = COUNT(DISTINCT{801, 802}) = 2       (KHÔNG phải 3)
total_revenue = SUM{50.00} = 50.00
avg_spending  = 50.00 ÷ COUNT(DISTINCT{801}) = 50.00 → "50.00"
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `2` | | |
| `total_revenue` | `"50.00"` | | |
| `avg_spending` | `"50.00"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-06-10` | | |
| `days_since_last_booking` | `43` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | `1` — dedupe `booking.id = 801` | | |

**Điểm mấu chốt:** `COUNT(DISTINCT booking.id)` tự nó đã chống đếm lặp, nên `booking_count` ra đúng kể cả khi code **không** cài quyết định #13. Thứ phân biệt được là **DQ event**. Nếu chạy ra `booking_count = 2` mà `DQ = 0` thì code chỉ đang dựa vào `DISTINCT`, chưa thật sự phát hiện trùng.

## Case 15 — Trùng `booking.id`, xung đột đóng góp metric

**Input:** customer `1` · hotel `10` = `"Da Nang"`, hotel `5` = `"Ha Noi"`

| Booking | Customer | Hotel | Status | Booking date | Total amount | Ghi chú |
|---:|---:|---:|---|---|---:|---|
| 801 | 1 | 10 | `completed` | 2026-05-01 | 100.00 | |
| 801 | 1 | **5** | `completed` | 2026-05-01 | 100.00 | Trùng ID, **lệch `hotel_id`** |
| 802 | 1 | 10 | `completed` | 2026-06-10 | 80.00 | |

| Transaction | Booking | Status | Amount | Currency |
|---:|---:|---|---:|---|
| 901 | 801 | `paid` | 50.00 | USD |
| 902 | 802 | `paid` | 30.00 | USD |

**So sánh hai bản `801`:**

```
bản 1: (1, 10, completed, 2026-05-01, 100.00, USD)
bản 2: (1,  5, completed, 2026-05-01, 100.00, USD)
           ↑ LỆCH hotel_id → cách ly TOÀN BỘ booking.id = 801 + DQ

Hệ quả dây chuyền: booking 801 bị cách ly
    → không thể làm parent cho Transaction
    → Transaction 901 mất hiệu lực
```

Cố ý chọn lệch ở `hotel_id` chứ không phải `status`. Nếu lệch `status` (ví dụ `completed` vs `cancelled`) thì Transaction `901` bị loại vì **hai lý do độc lập** — quyết định #13 và quyết định #7 — nên case không phân biệt được code cài rule nào. Lệch `hotel_id` khiến quyết định #13 là lý do **duy nhất**.

**Lọc phạm vi:**

```
Booking Count Scope      = {802}       801 bị cách ly hoàn toàn
Completed Booking Scope  = {802}
Paid Transaction Scope   = {902}       901 mất parent hợp lệ
```

**Áp công thức:**

```
booking_count           = COUNT{802} = 1
first_booking_date      = MIN{2026-06-10} = 2026-06-10    ← KHÔNG phải 05-01
last_booking_date       = MAX{2026-06-10} = 2026-06-10
days_since_last_booking = 2026-07-23 − 2026-06-10 = 43
total_revenue           = SUM{30.00} = 30.00              ← 50.00 mất theo parent
avg_spending            = 30.00 ÷ COUNT(DISTINCT{802}) = 30.00 → "30.00"
favorite_hotel_id       = trên {802}: hotel 10 có 1 → 10
favorite_location       = trim("Da Nang") = "Da Nang"
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `1` | | |
| `total_revenue` | `"30.00"` | | |
| `avg_spending` | `"30.00"` | | |
| `first_booking_date` | `2026-06-10` | | |
| `last_booking_date` | `2026-06-10` | | |
| `days_since_last_booking` | `43` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |
| **DQ event** | ≥ `1` — cách ly `booking.id = 801` · xem **Q1**, **Q3** | | |

**Điểm mấu chốt:** case nặng nhất — **một dòng dữ liệu hỏng làm đổi cả 8 feature**. Đáng chú ý nhất là `first_booking_date` nhảy từ `2026-05-01` sang `2026-06-10`, vì booking sớm nhất đã bị cách ly.

Đây cũng là case duy nhất kiểm được mệnh đề *"Booking bị cách ly không thể làm parent cho Transaction"* — nếu `total_revenue` chạy ra `80.00` thì code đã cách ly booking nhưng **quên** chặn Transaction con.

## Case 16 — Làm tròn `avg_spending`

Dùng **2 customer**: một kiểm *có làm tròn không*, một kiểm *làm tròn theo chế độ nào*.

Hotel `10` = `"Da Nang"`, hotel `5` = `"Ha Noi"`.

### Customer 1 — có làm tròn không

| Booking | Status | Booking date | Hotel |
|---:|---|---|---:|
| 801 | `completed` | 2026-05-01 | 10 |
| 802 | `completed` | 2026-06-10 | 10 |
| 803 | `confirmed` | 2026-07-20 | 5 |

| Transaction | Booking | Status | Amount | Currency |
|---:|---:|---|---:|---|
| 901 | 801 | `paid` | 40.00 | USD |
| 902 | 802 | `paid` | 30.00 | USD |
| 903 | 803 | `paid` | 30.00 | USD |

**Áp công thức:**

```
total_revenue = SUM{40.00, 30.00, 30.00} = 100.00        ← KHÔNG làm tròn
avg_spending  = 100.00 ÷ COUNT(DISTINCT{801, 802, 803})
              = 100.00 ÷ 3
              = 33.3333333…                              ← chia Decimal thuần
              → ROUND(2, HALF_UP) = 33.33
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `3` | | |
| `total_revenue` | `"100.00"` | | |
| `avg_spending` | `"33.33"` | | |
| `first_booking_date` | `2026-05-01` | | |
| `last_booking_date` | `2026-07-20` | | |
| `days_since_last_booking` | `3` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |

Nếu chạy ra chuỗi dài kiểu `"33.33333333333333333333333333"` thì code **chưa làm tròn**.

### Customer 2 — chế độ làm tròn nào

8 booking `completed`, cùng ngày `2026-06-10`, cùng hotel `10`, mỗi booking đúng 1 Transaction `paid` USD:

| Booking | Amount |
|---:|---:|
| 821 – 824 | `1.00` mỗi cái |
| 825 – 828 | `0.25` mỗi cái |

**Áp công thức:**

```
total_revenue = (4 × 1.00) + (4 × 0.25) = 4.00 + 1.00 = 5.00
avg_spending  = 5.00 ÷ COUNT(DISTINCT{821…828})
              = 5.00 ÷ 8
              = 0.625                        ← ĐÚNG điểm giữa
              → ROUND_HALF_UP   = 0.63   ✓ theo quyết định #14
              → ROUND_HALF_EVEN = 0.62   ✗ mặc định của Python Decimal
```

| Feature | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| `booking_count` | `8` | | |
| `total_revenue` | `"5.00"` | | |
| `avg_spending` | `"0.63"` | | |
| `first_booking_date` | `2026-06-10` | | |
| `last_booking_date` | `2026-06-10` | | |
| `days_since_last_booking` | `43` | | |
| `favorite_hotel_id` | `10` | | |
| `favorite_location` | `"Da Nang"` | | |

| | Kỳ vọng | Thực tế | Khớp |
|---|---|---|---|
| **DQ event** (cả case) | `0` | | |

**Điểm mấu chốt:** hai customer bắt hai lỗi **khác nhau**.

| Chạy ra | Nghĩa là |
|---|---|
| C1 `"33.33"` · C2 `"0.63"` | Đúng hoàn toàn |
| C1 chuỗi dài · C2 chuỗi dài | Chưa làm tròn — **F3** |
| C1 `"33.33"` · C2 `"0.62"` | Có làm tròn nhưng **sai chế độ** — lỗi khác hẳn |

`0.625` là giá trị duy nhất trong cả 16 case phân biệt được `HALF_UP` với `HALF_EVEN`. Không có customer 2 thì không kết luận được chế độ.

---

# Phần 4 — Truy vết độ phủ

Mỗi quyết định nghiệp vụ phải có ít nhất một case chạm tới.

| Quyết định | Case phủ |
|---|---|
| #1 Status đếm `booking_count` | 3, 4 |
| #2 Nguồn revenue | 2 |
| #3 Chỉ USD, không quy đổi | **6** |
| #4 Mốc `booking_date` | 2, 3 |
| #5 Favorite Hotel, hòa `MIN(hotel_id)` | 3 (thắng bằng count), 5 (thắng bằng hòa) |
| #6 Loyalty | — hoãn Sprint 2, không sinh feature |
| #7 Transaction hợp lệ | 4 (parent cancelled), **10** (orphan) |
| #8 Mốc thời gian revenue | **11** (biên cutoff), **12** (thiếu offset) |
| #9 Mẫu số `avg_spending` | 2, 8, 9, 16 |
| #10 Trùng `transaction.id` | **7** (dedupe), **8** (cách ly) |
| #11 Validation `amount` | **9** |
| #12 Chuẩn hóa `favorite_location` | **13** (3 nhánh) |
| #13 Trùng `booking.id` | **14** (dedupe), **15** (cách ly + dây chuyền) |
| #14 Làm tròn `avg_spending` | **16** (có làm tròn không + chế độ nào) |

14/14 quyết định được phủ. #6 trống là hợp lệ vì Sprint 1 không sinh feature loyalty nào.

---

# Phần 5 — Câu hỏi phát sinh khi tính tay

Bốn chỗ tài liệu chưa đủ rõ, phát hiện **trước khi chạy pipeline**. Không tự suy diễn khi điền cột kỳ vọng; xử ở bước 4.

**Q1 — Cách ly một ID sinh mấy DQ event?**

Quyết định #10 và #13 nói "ghi Data Quality Issue" nhưng không nói ghi **một event cho cả ID** hay **một event cho mỗi bản ghi trùng**. Ảnh hưởng case 8 và 15, và ảnh hưởng con số tổng trong Data Quality Report. Cần Vương chốt.

**Q2 — `total_revenue = 0` từ Transaction hợp lệ ghi thế nào?**

Contract quy định mặc định `"0"` khi **không có** Transaction hợp lệ. Case 9 lại **có** một Transaction hợp lệ với `amount = 0.00`, nên tổng là `0.00`. Ghi `"0"` hay `"0.00"`?

Về giá trị thì bằng nhau, nhưng đây là **string** nên khác nhau về mặt chuỗi, và consumer Sprint 2 so sánh string sẽ thấy hai giá trị khác. Cần chốt quy tắc định dạng.

**Q3 — Booking bị cách ly có làm Transaction con sinh thêm event orphan không?**

Case 15. Booking `801` bị cách ly → Transaction `901` mất parent. Nó chỉ được ghi nhận qua event cách ly booking, hay còn sinh thêm một event orphan riêng?

Nếu có thì một lỗi gốc sinh nhiều event, làm số liệu Data Quality Report phồng lên và khó truy nguyên. Chạy case 15 xem hành vi thực tế trước, rồi hỏi.

**Q4 — Quyết định #12 mô tả một tình huống không tồn tại. — ĐÃ XỬ LÝ 29/07**

#12 ghi `city` **rỗng hoặc `null`** → `null` + DQ Issue. Nhưng `contracts/hotel.py` khai `city: str` không cho phép `null`, nên Hotel có `city = null` bị loại ngay ở tầng parse và không bao giờ đi tới bước tính `favorite_location`.

Đây là **lỗi tài liệu**, không phải lỗi code. Quyết định #12 do Owner tài liệu tự đưa ra (commit `4d58b8a`, 28/07), Lead chưa từng sửa nội dung này, nên sửa trực tiếp không cần chờ duyệt — chỉ báo lại Vương ở lần review tới.

Đã sửa 3 chỗ:

| File | Sửa gì |
|---|---|
| `business_definition.md` — quyết định #12 | Bỏ vế `null`, ghi rõ `city = null` do tầng parse xử lý |
| `business_definition.md` §2 | `rỗng/null` → `rỗng sau trim` |
| `favorite_hotel.md` — bảng giá trị đầu ra | Bỏ dòng `null`, thêm ghi chú giải thích |

`metric_definitions.md` và `customer_dictionary.md` vốn đã chỉ nói "rỗng", không phải sửa.

---

# Phần 6 — Phân loại chênh lệch

Điền sau khi chạy pipeline (bước 4). Mỗi chênh lệch xếp vào một trong ba loại:

| Loại | Nghĩa | Xử lý |
|---|---|---|
| Lỗi implementation | Code không làm đúng điều tài liệu nói | Chuyển Toàn, kèm fixture chứng minh |
| Lỗi tài liệu | Tài liệu chưa đủ rõ, hiểu được hai cách | Tự sửa; báo Vương nếu đụng quyết định nghiệp vụ |
| Chấp thuận có lý do | Lệch nhưng không đáng sửa ở Sprint 1 | Ghi lý do và điều kiện xem lại Sprint 2 |

| Case | Feature / Event | Kỳ vọng | Thực tế | Loại | Hướng xử lý | Trạng thái |
|---|---|---|---|---|---|---|
| | | | | | | |

## Sai lệch đã biết trước khi chạy

| # | Nội dung | Case chứng minh | Trạng thái |
|---|---|---|---|
| F1 | `feature_dataset.py` không `trim` `Hotel.city` | 13 | Đã đóng — Vương sửa tại `46e882a` |
| F2 | `checks.py` không kiểm trùng `booking.id` | 14, 15 | Đã đóng — Vương sửa tại `46e882a` |
| F4 | Ghi chú `amount: float` trong contract đã cũ | — | Đã đóng — Vương sửa thành `Decimal` |
| **F3** | `metrics.py` chia `Decimal` thuần, chưa làm tròn theo #14 | **16** | **CÒN MỞ** — `dev` chưa nhận quyết định #14 |
