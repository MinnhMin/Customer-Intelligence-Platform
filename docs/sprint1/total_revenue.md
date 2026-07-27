# Định nghĩa metric Total Revenue

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Định nghĩa Business Metrics (phần: Total Revenue) |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Reviewer** | Cao Đặng Quốc Vương (Lead) — phê duyệt định nghĩa nghiệp vụ · Nguyễn Khánh Toàn — xác nhận tính sẵn sàng của nguồn dữ liệu |
| **Trạng thái** | **ĐỀ XUẤT** — chờ Lead phê duyệt |
| **Phụ thuộc** | [Định nghĩa Booking hợp lệ](valid_booking_scope.md) |
| **Nguồn** | Sprint Book §5, §6, §12 Demo 4 · `contracts/booking.py` · `contracts/transaction.py` · `docs/metric_definitions.md` |

> Trả lời câu hỏi nghiệp vụ:
>
> - *Tổng doanh thu của khách hàng là bao nhiêu?*

---

## 1. Định nghĩa

**Total Revenue (`total_revenue`)** là **tổng doanh thu phát sinh từ các Revenue-Eligible Booking của một khách hàng**, sau khi quy đổi về **một đơn vị tiền tệ thống nhất**.

**Revenue-Eligible Booking** là **tập con của Booking hợp lệ (Valid Booking)** theo tài liệu **Định nghĩa Booking hợp lệ**, tức là booking đồng thời thỏa mãn:

- `status = completed`
- `check_in <= as_of_date`

Do đó:

- Chỉ booking `completed` được tính vào doanh thu.
- Booking `pending`, `confirmed` và `cancelled` **không** được tính.
- Booking có `check_in > as_of_date` **không** được tính.

### Công thức

```text
total_revenue
    = Σ converted_amount(b)
      với mọi booking b thuộc Revenue-Eligible Booking của khách
```

Trong đó:

- `b` là một booking.
- `converted_amount(b)` là giá trị của booking `b` sau khi quy đổi về đơn vị tiền tệ chuẩn.

```text
converted_amount(b)
    = total_amount(b) × exchange_rate(b.currency → base_currency)
```

| Thuộc tính | Giá trị |
|---|---|
| **Kiểu dữ liệu** | Decimal |
| **Đơn vị** | Một đơn vị tiền tệ thống nhất (xem Mục 3) |
| **Giá trị nhỏ nhất** | `0` |
| **Khi khách không có Revenue-Eligible Booking** | `total_revenue = 0` (không phải `NULL`) |

---

## 2. Nguồn giá trị doanh thu

Contract của Team A cung cấp hai nguồn dữ liệu có thể sử dụng để tính doanh thu:

| Nguồn | Ý nghĩa | Ưu điểm | Điểm cần lưu ý |
|---|---|---|---|
| `booking.total_amount` | Giá trị của booking | Chỉ cần API `bookings`; đơn giản; khớp implementation hiện tại | Có thể khác số tiền thực thu |
| `transaction.amount` (`status = paid`) | Số tiền thực thanh toán | Phản ánh dòng tiền thực nhận | Cần thêm API `transactions`; phải xử lý hoàn tiền (`refunded`) |

### Đề xuất cho Sprint 1

Sử dụng **`booking.total_amount`** của các **Revenue-Eligible Booking**.

**Cơ sở nghiệp vụ**

- Chỉ phụ thuộc vào API `bookings`, giúp giảm độ phức tạp của pipeline.
- Phù hợp với `metric_definitions.md` và implementation hiện tại trong `metrics.py`.
- Việc sử dụng `transaction.amount` sẽ được xem xét ở giai đoạn sau khi cần phản ánh dòng tiền thực nhận hoặc xử lý hoàn tiền.

> **Cần Lead phê duyệt:** lựa chọn nguồn doanh thu chính thức (`booking.total_amount` hoặc `transaction.amount`). Nếu chọn `transaction.amount`, cần bổ sung quy tắc chỉ cộng giao dịch `status = paid` và xử lý các giao dịch `refunded`.

---

## 3. Quy đổi tiền tệ

Mỗi booking có field `currency`. **Không được cộng trực tiếp các giá trị có đơn vị tiền tệ khác nhau.**

Mọi giá trị phải được quy đổi về **một đơn vị tiền tệ chuẩn (base currency)** trước khi cộng dồn.

### Công thức quy đổi

```text
converted_amount(b)
    = total_amount(b) × exchange_rate(b.currency → base_currency)
```

Trong đó:

- `base_currency` được cấu hình cho toàn hệ thống.
- `exchange_rate` được đọc từ file cấu hình hoặc nguồn dữ liệu cấu hình, **không hardcode trong code**.

**Cơ sở nghiệp vụ**

- Cộng trực tiếp các giá trị ở các đơn vị tiền tệ khác nhau sẽ tạo ra kết quả không có ý nghĩa.
- Tách tỷ giá khỏi logic tính toán giúp dễ cập nhật, tái lập kết quả và kiểm thử.

> **Cần Lead/Toàn phê duyệt:** đơn vị tiền tệ chuẩn (đề xuất `VND`) và nguồn tỷ giá. Nếu dữ liệu thực tế chỉ có một loại tiền tệ thì bước quy đổi không phát sinh, tuy nhiên quy tắc vẫn được giữ để bảo đảm khả năng mở rộng.

---

## 4. Xử lý giá trị bất thường

| Trường hợp | Cách xử lý |
|---|---|
| `total_amount = NULL` | Coi là `0` khi cộng dồn và ghi nhận Data Quality Issue |
| `total_amount = 0` | Giữ nguyên `0` |
| `total_amount < 0` | Không đưa vào doanh thu; ghi nhận Data Quality Issue để xác minh nghiệp vụ |

**Cơ sở nghiệp vụ**

Theo Data Dictionary, `total_amount` có thể mang giá trị âm. Giá trị này cần được xác minh là điều chỉnh nghiệp vụ hay hoàn tiền trước khi ảnh hưởng đến metric `total_revenue`.

---

## 5. Ví dụ kiểm tra thủ công

Giả sử:

```text
as_of_date   = 27/07/2026
base_currency = VND
exchange_rate:
    1 USD = 25.000 VND
```

Khách hàng Y có các booking sau:

| booking.id | status | total_amount | currency | Revenue-Eligible? |
|---|---|---:|---|:---:|
| 201 | completed | 200 | USD | Có |
| 202 | completed | 3.000.000 | VND | Có |
| 203 | cancelled | 100 | USD | Không(đã hủy) |

Quy đổi:

```text
Booking 201
converted_amount
= 200 × 25.000
= 5.000.000 VND

Booking 202
converted_amount
= 3.000.000 VND

Booking 203
Không thuộc Revenue-Eligible Booking
```

Kết quả:

```text
total_revenue
= 5.000.000
+ 3.000.000
= 8.000.000 VND
```

---

## 6. Tiêu chí nghiệm thu

- [x] Định nghĩa rõ tập Revenue-Eligible Booking được sử dụng.
- [x] Công thức metric được phát biểu rõ ràng.
- [x] Quy định kiểu dữ liệu, đơn vị và giá trị mặc định (`0`, không phải `NULL`).
- [x] Quy tắc quy đổi tiền tệ được mô tả rõ ràng.
- [x] Quy tắc xử lý giá trị `NULL`, `0` và giá trị âm được xác định.
- [ ] Lead phê duyệt nguồn doanh thu (`booking.total_amount` hoặc `transaction.amount`).
- [ ] Lead/Toàn phê duyệt đơn vị tiền tệ chuẩn và nguồn tỷ giá.
- [ ] Kết quả kiểm tra thủ công khớp với kết quả hệ thống sau khi có dữ liệu.
- [ ] Lead phê duyệt tài liệu.

---

## 7. Quan hệ với các metric khác

| Metric | Quan hệ |
|---|---|
| `total_revenue` | Cộng trên Revenue-Eligible Booking (tập con của Booking hợp lệ) |
| `booking_count` | Đếm trên Booking hợp lệ (gồm `pending`, `confirmed`, `completed`) |
| `avg_spending` | Dẫn xuất từ `total_revenue`; tử số và mẫu số phải sử dụng cùng tập Revenue-Eligible Booking (định nghĩa trong tài liệu riêng) |

---

## 8. Tóm tắt định nghĩa

```text
Valid Booking
    = status ∈ {pending, confirmed, completed}
      AND check_in <= as_of_date

Revenue-Eligible Booking
    = Valid Booking
      AND status = completed

converted_amount(b)
    = total_amount(b)
      × exchange_rate(b.currency → base_currency)

total_revenue
    = Σ converted_amount(b)
      với mọi booking b thuộc Revenue-Eligible Booking của khách
```