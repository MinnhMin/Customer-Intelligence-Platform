# Định nghĩa phạm vi booking hợp lệ

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Định nghĩa Business Metrics (phần: phạm vi booking hợp lệ) |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Nguồn** | Sprint Book §6, §12 Demo 4 · `contracts/booking.py` · `docs/sprint1/team_a_contract_data_dictionary.md` |

> Đây là **căn cứ gốc** cho toàn bộ Customer Metrics và Customer Feature Dataset. Mọi metric downstream tham chiếu định nghĩa này thay vì tự định nghĩa lại phạm vi.

---

## 1. Đầu vào

Enum `booking.status` do contract Team A công bố (`contracts/booking.py`, data dictionary §Booking) gồm **4 trạng thái**, không có giá trị nào khác:

| Trạng thái | Ý nghĩa nghiệp vụ |
|---|---|
| `pending` | Booking đã tạo, chưa xác nhận |
| `confirmed` | Booking đã xác nhận, chưa hoàn tất lưu trú |
| `completed` | Đã hoàn tất lưu trú |
| `cancelled` | Đã hủy |

Các field liên quan: `status`, `check_in` (date), `check_out` (date), `booking_date` (date), `total_amount`, `currency`.

---

## 2. Định nghĩa phạm vi

Doanh thu và số lần đặt phòng có ngữ nghĩa khác nhau, nên phạm vi booking chia làm **hai nhóm lồng nhau**:

### Booking hợp lệ — dùng cho hầu hết metric

**Booking hợp lệ = booking KHÔNG bị hủy** → `status ∈ {pending, confirmed, completed}`.

Dùng cho: `booking_count` (Total Booking), `first_booking_date`, `last_booking_date`, `favorite_hotel` và mọi metric đếm/thời gian.

**Căn cứ:** một booking đã hủy không phản ánh hành vi lưu trú thực; nhưng pending/confirmed vẫn là ý định đặt phòng có thật của khách.

### Booking tính doanh thu — tập con của booking hợp lệ

**Booking tính doanh thu = booking đã hoàn tất** → `status = completed`.

Dùng cho: `total_revenue`.

**Căn cứ:** chỉ ghi nhận doanh thu khi lưu trú đã hoàn tất; pending/confirmed chưa chắc chắn, cancelled không phát sinh doanh thu.

> Chỉ chốt booking nào đủ điều kiện tính doanh thu. Việc **lấy số tiền từ field nào** (`booking.total_amount` — giá trị booking, hay `transaction.amount` — số tiền thực thanh toán) và **quy đổi tiền tệ** thuộc phần định nghĩa Total Revenue.

---

## 3. Phân loại

Bảng dưới bảo đảm tiêu chí nghiệm thu *"không tồn tại trạng thái chưa được phân loại"*:

| `status` | Đếm vào `booking_count` | Tính vào `total_revenue` | Vào first/last date & favorite hotel |
|---|:---:|:---:|:---:|
| `pending` | Có | Không | Có |
| `confirmed` | Có | Không | Có |
| `completed` | Có | Có | Có |
| `cancelled` | Không | Không | Không |

Diễn giải:

- `pending`, `confirmed`, `completed` -> tính vào `booking_count`, first/last date, favorite hotel.
- `completed` -> tính thêm vào `total_revenue`.
- `cancelled` -> không tính vào bất kỳ metric nào.

**Trả lời [Demo 4] "Revenue có bao gồm booking bị hủy không?"** -> **KHÔNG.** Doanh thu chỉ tính booking `completed`; booking `cancelled` bị loại khỏi mọi metric.

---

## 4. Xử lý booking có ngày nhận phòng trong tương lai

Một số booking (`pending`/`confirmed`) có `check_in > as_of_date` (kỳ lưu trú tương lai tại thời điểm chụp dữ liệu).

**Đề xuất:** **loại** các booking có `check_in > as_of_date` khỏi mọi metric lịch sử.

- **Căn cứ:** metric mô tả lịch sử lưu trú *đã xảy ra* tính đến `as_of_date`; một kỳ lưu trú chưa diễn ra không nên làm sai lệch `booking_count`, `last_booking_date` hay doanh thu.
- **Khớp code hiện tại:** `src/customer_intelligence/customer360/metrics.py` đã lọc `b.check_in <= as_of_date` trước khi áp các bộ lọc trạng thái.
- Bộ lọc `as_of_date` áp **trước**, sau đó mới áp phân loại trạng thái ở §3.

> `as_of_date` là mốc chụp dữ liệu của mỗi lần chạy; định nghĩa chi tiết `as_of_date` và `days_since_last_booking` thuộc phần định nghĩa First/Last Booking Date.

---

## 5. Tiêu chí

- [x] Cả 4 trạng thái `booking.status` được phân loại dứt khoát, không còn trạng thái chưa xác định.
- [x] Trả lời rõ câu Demo 4: revenue **không** gồm booking hủy.
- [x] Quy tắc booking tương lai được phát biểu và khớp code hiện tại.
- [ ] **Lead (Vương) phê duyệt** phạm vi booking và quy tắc booking tương lai.

---

## 6. Ảnh hưởng downstream

| Metric nhận phạm vi | Cách dùng |
|---|---|
| Total Booking (`booking_count`) | Đếm trên booking hợp lệ |
| Total Revenue (`total_revenue`) | Cộng dồn trên booking tính doanh thu |
| First / Last Booking Date | Trên booking hợp lệ |
| Favorite Hotel | Trên booking hợp lệ |
| Customer Feature Dataset | `booking_count` kế thừa phạm vi tương ứng |
