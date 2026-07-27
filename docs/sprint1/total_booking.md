# Định nghĩa metric Total Booking

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Định nghĩa Business Metrics (phần: Total Booking) |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Reviewer** | Cao Đặng Quốc Vương (Lead) — kiểm tra tính nhất quán với định nghĩa Booking hợp lệ |
| **Trạng thái** | **ĐỀ XUẤT** — chờ Lead phê duyệt |
| **Phụ thuộc** | [Định nghĩa Booking hợp lệ](valid_booking_scope.md) |
| **Nguồn** | Sprint Book §5, §6 · `contracts/booking.py` · `docs/metric_definitions.md` |

> Trả lời các câu hỏi nghiệp vụ:
>
> - *Khách hàng đã từng đặt phòng chưa?*
> - *Khách hàng đã thực hiện bao nhiêu lần đặt phòng?*

---

## 1. Định nghĩa

**Total Booking (`booking_count`)** là **tổng số Booking hợp lệ (Valid Booking)** của một khách hàng.

**Tập booking áp dụng:** **Booking hợp lệ (Valid Booking)** theo tài liệu **Định nghĩa Booking hợp lệ**, tức là booking đồng thời thỏa mãn:

- `status ∈ {pending, confirmed, completed}`
- `check_in <= as_of_date`

Do đó:

- Booking có `status = cancelled` **không** được đếm.
- Booking có `check_in > as_of_date` **không** được đếm.

### Công thức

```text
booking_count
    = COUNT(Valid Booking)
```

Trong đó:

- Mỗi booking được nhận diện bởi `booking.id`.
- Mỗi `booking.id` chỉ được tính tối đa một lần.

| Thuộc tính | Giá trị |
|---|---|
| **Kiểu dữ liệu** | Integer |
| **Đơn vị** | Lần đặt phòng |
| **Giá trị nhỏ nhất** | `0` |
| **Khi khách không có Booking hợp lệ** | `booking_count = 0` (không phải `NULL`) ||

---

## 2. Quy tắc đếm

### Định danh booking
Mỗi booking được định danh bởi **`booking.id`**.

Metric `booking_count` được tính bằng cách đếm số **`booking.id` duy nhất** thuộc tập **Booking hợp lệ (Valid Booking)**.

### Dữ liệu trùng

Theo contract của Team A, `booking.id` là khóa định danh của booking.

Nếu phát hiện nhiều bản ghi có cùng `booking.id`, đây được xem là **lỗi dữ liệu (Data Quality Issue)** và cần được xử lý trong quy trình Data Quality, **không** xử lý bằng cách thay đổi công thức của metric.

### Không suy luận booking trùng

Metric **không** tự suy luận hai booking là trùng nhau chỉ vì:

- cùng khách hàng,
- cùng khách sạn,
- cùng ngày nhận phòng,
- hoặc cùng giá trị.

Hai booking có `booking.id` khác nhau luôn được coi là **hai lần đặt phòng độc lập**, trừ khi Team A xác nhận đó là dữ liệu nhân bản.

---

## 3. Ví dụ kiểm tra thủ công

Giả sử:

```text
as_of_date = 27/07/2026
```

Khách X có các booking sau:

| booking.id | status | check_in | Thuộc Valid Booking? |
|---|---|---|---|
| 101 | completed | 10/06/2026 | Có |
| 102 | confirmed | 20/07/2026 | Có |
| 103 | cancelled | 15/06/2026 | Không |
| 104 | pending | 05/08/2026 | Không |

Kết quả:

```text
booking_count = 2
```

Chỉ hai booking `101` và `102` được tính.

---

## 4. Tiêu chí nghiệm thu

- [x] Định nghĩa rõ tập Booking hợp lệ (Valid Booking) được sử dụng.
- [x] Công thức metric được phát biểu rõ ràng.
- [x] Quy định kiểu dữ liệu, đơn vị và giá trị mặc định (`0`, không phải `NULL`).
- [x] Quy tắc đếm theo `booking.id` được mô tả rõ.
- [x] Quy tắc xử lý dữ liệu trùng được xác định.
- [x] Nhất quán với tài liệu **Định nghĩa Booking hợp lệ (Valid Booking)**.
- [ ] Kết quả kiểm tra thủ công khớp với kết quả hệ thống sau khi có dữ liệu.
- [ ] Leader phê duyệt.

## 5. Quan hệ với các metric khác

| Metric | Quan hệ |
|---|---|
| `booking_count` | Đếm trên tập Booking hợp lệ (Valid Booking) |
| `total_revenue` | Chỉ tính trên Revenue-Eligible Booking (tập con của Booking hợp lệ) |
| `first_booking_date` | Sử dụng cùng tập Booking hợp lệ |
| `last_booking_date` | Sử dụng cùng tập Booking hợp lệ |
| `favorite_hotel` | Sử dụng cùng tập Booking hợp lệ |

---

## 6. Tóm tắt định nghĩa

```text
Valid Booking
    = status ∈ {pending, confirmed, completed}
      AND check_in <= as_of_date

booking_count
    = COUNT(Valid Booking)
```