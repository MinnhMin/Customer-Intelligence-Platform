# Quy tắc phân loại booking booking hợp lệ

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Định nghĩa Business Metrics (phần: Booking hợp lệ) |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Nguồn** | Sprint Book §6, §12 Demo 4 · `contracts/booking.py` · `docs/sprint1/team_a_contract_data_dictionary.md` |

> Đây là **định nghĩa chuẩn (single source of truth)** cho toàn bộ Customer Metrics và Customer Feature Dataset. Mọi metric downstream phải tham chiếu định nghĩa này thay vì tự xây dựng quy tắc riêng.

---

## 1. Nguồn dữ liệu đầu vào

Enum `booking.status` do Team A công bố (`contracts/booking.py`, Data Dictionary §Booking) gồm **4 trạng thái** và không tồn tại giá trị nào khác:

| Trạng thái | Ý nghĩa nghiệp vụ |
|---|---|
| `pending` | Booking đã được tạo, đang chờ xác nhận |
| `confirmed` | Booking đã được xác nhận, chưa hoàn tất lưu trú |
| `completed` | Khách đã hoàn tất kỳ lưu trú |
| `cancelled` | Booking đã bị hủy |

Các field liên quan:

- `status`
- `check_in`
- `check_out`
- `booking_date`
- `total_amount`
- `currency`

---

## 2. Định nghĩa Booking hợp lệ (Valid Booking)

Một booking được coi là **Booking hợp lệ (Valid Booking)** khi **đồng thời** thỏa mãn cả hai điều kiện sau:

1. `status ∈ {pending, confirmed, completed}`
2. `check_in <= as_of_date`

Trong đó:

- Điều kiện trạng thái loại bỏ các booking đã bị hủy (`cancelled`).
- Điều kiện `check_in <= as_of_date` bảo đảm chỉ xét các kỳ lưu trú đã bắt đầu tại thời điểm chụp dữ liệu.

Booking hợp lệ được sử dụng cho hầu hết các Customer Metrics như:

- `booking_count`
- `first_booking_date`
- `last_booking_date`
- `favorite_hotel`

**Cơ sở nghiệp vụ**

- Booking bị hủy không phản ánh hành vi lưu trú của khách hàng.
- Booking có kỳ lưu trú hoàn toàn nằm trong tương lai chưa nên được tính vào các metric mô tả lịch sử khách hàng.

---

## 3. Booking đủ điều kiện ghi nhận doanh thu (Revenue-Eligible Booking)

Booking đủ điều kiện ghi nhận doanh thu (**Revenue-Eligible Booking**) là **tập con của Booking hợp lệ** và phải thỏa mãn:

- `status = completed`

Booking này được sử dụng cho metric:

- `total_revenue`

**Cơ sở nghiệp vụ**

Doanh thu chỉ được ghi nhận khi khách đã hoàn tất kỳ lưu trú. Các booking ở trạng thái `pending` hoặc `confirmed` vẫn có khả năng thay đổi hoặc bị hủy, vì vậy không được tính vào doanh thu.

> Tài liệu này **chỉ định nghĩa phạm vi booking được phép tính doanh thu**. Việc xác định doanh thu lấy từ `booking.total_amount` hay `transaction.amount`, cũng như quy đổi tiền tệ, sẽ được mô tả trong tài liệu định nghĩa metric **Total Revenue**.

---

## 4. Phân loại theo trạng thái

Bảng dưới đây bảo đảm toàn bộ giá trị của `booking.status` đều được phân loại rõ ràng.

| `status` | Booking hợp lệ | Revenue-Eligible Booking | Dùng cho `booking_count`, `first_booking_date`, `last_booking_date`, `favorite_hotel` |
|---|:---:|:---:|:---:|
| `pending` | Có | Không | Có |
| `confirmed` | Có | Không | Có |
| `completed` | Có | Có | Có |
| `cancelled` | Không | Không | Không |

Tóm tắt:
- `pending`, `confirmed`, `completed` → thuộc **Booking hợp lệ**.
- `completed` → đồng thời thuộc **Revenue-Eligible Booking**.
- `cancelled` → bị loại khỏi toàn bộ Customer Metrics.

**Trả lời câu hỏi Demo 4**

> **Revenue có bao gồm booking bị hủy không?**

**Không.**

Metric `total_revenue` chỉ tính các booking có `status = completed`.

---

## 5. Quy tắc xử lý Booking trong tương lai

Một số booking ở trạng thái `pending` hoặc `confirmed` có:

```
check_in > as_of_date
```

Các booking này **không được coi là Booking hợp lệ** tại thời điểm tính toán metric và bị loại khỏi toàn bộ Customer Metrics.

**Cơ sở nghiệp vụ**
Customer Metrics phản ánh lịch sử hành vi của khách hàng tại thời điểm `as_of_date`. Một kỳ lưu trú chưa bắt đầu không nên ảnh hưởng đến:
- `booking_count`
- `last_booking_date`
- `favorite_hotel`
- `total_revenue`

**Triển khai hiện tại**

Code trong:
```
src/customer_intelligence/customer360/metrics.py
```

đã áp dụng bộ lọc:

```
check_in <= as_of_date
```

trước khi thực hiện phân loại theo `booking.status`.

> `as_of_date` là thời điểm chụp dữ liệu của mỗi lần chạy pipeline. Định nghĩa chi tiết của `as_of_date` và metric `days_since_last_booking` được mô tả trong tài liệu **First/Last Booking Date**.

---

## 6. Tiêu chí nghiệm thu

- [x] Cả bốn trạng thái của `booking.status` được phân loại đầy đủ và không còn trạng thái chưa xác định.
- [x] Trả lời rõ yêu cầu Demo 4: doanh thu **không** bao gồm booking bị hủy.
- [x] Quy tắc xử lý booking trong tương lai được định nghĩa thống nhất và khớp với implementation hiện tại.
- [ ] Leader phê duyệt định nghĩa Booking hợp lệ và Revenue-Eligible Booking.
---

## 7. Ảnh hưởng downstream

| Thành phần downstream | Cách sử dụng |
|---|---|
| `booking_count` | Đếm trên Booking hợp lệ |
| `total_revenue` | Cộng trên Revenue-Eligible Booking |
| `first_booking_date` | Tính trên Booking hợp lệ |
| `last_booking_date` | Tính trên Booking hợp lệ |
| `favorite_hotel` | Tính trên Booking hợp lệ |
| Customer Feature Dataset | Kế thừa trực tiếp phạm vi của các metric tương ứng |

## 8. Tóm tắt định nghĩa

```text
Valid Booking
    = status ∈ {pending, confirmed, completed}
      AND check_in <= as_of_date

Revenue-Eligible Booking
    = Valid Booking
      AND status = completed
```
