# Business Definition Document (KPI Definition)

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Định nghĩa Business Metrics (bản tổng hợp) |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Reviewer** | Cao Đặng Quốc Vương (Lead) — tài liệu là căn cứ trả lời Demo 4 và là đầu vào cho Customer Dictionary / Business Definition (`S1-DOC-01`) |
| **Trạng thái** | **ĐỀ XUẤT** — chờ Lead phê duyệt |
| **Phụ thuộc** | [Booking hợp lệ](valid_booking_scope.md) · [Total Booking](total_booking.md) · [Total Revenue](total_revenue.md) · [First/Last Booking Date](first_last_booking_date.md) · [Favorite Hotel](favorite_hotel.md) |
| **Nguồn** | Sprint Book §5, §6, §8 (Epic 3), §12 Demo 4 |

> Tài liệu tổng hợp toàn bộ định nghĩa Business Metrics của Customer 360. Người đọc ngoài nhóm có thể dựa vào tài liệu này để hiểu ý nghĩa và **tính thủ công** ra kết quả trùng khớp với hệ thống.

---

## 1. Nguyên tắc chung

Mọi metric được tính trên các tập booking chuẩn định nghĩa trong [Booking hợp lệ](valid_booking_scope.md):

```text
Valid Booking (Booking hợp lệ)
    = status ∈ {pending, confirmed, completed}
      AND check_in <= as_of_date

Revenue-Eligible Booking
    = Valid Booking
      AND status = completed
```

- **`as_of_date`** là mốc chụp dữ liệu của mỗi lần chạy pipeline; mọi metric theo thời gian tính so với mốc này.
- Booking `cancelled` và booking có `check_in` trong tương lai bị loại khỏi toàn bộ metric.
- Đây là **định nghĩa chuẩn (single source of truth)**; các tài liệu chi tiết và code phải nhất quán với tài liệu này.

---

## 2. Bảng tổng hợp Business Metrics

| Metric | Câu hỏi nghiệp vụ | Tập booking | Công thức | Kiểu | Khi không có booking |
|---|---|---|---|---|---|
| `booking_count` | Đã từng đặt phòng chưa? Bao nhiêu lần? | Valid Booking | `COUNT(booking.id)` | Integer | `0` |
| `total_revenue` | Tổng doanh thu? | Revenue-Eligible | `Σ (total_amount quy đổi về base currency)` | Decimal | `0` |
| `first_booking_date` | Đặt phòng lần đầu khi nào? | Valid Booking | `MIN(booking_date)` | Date | `NULL` |
| `last_booking_date` | Lần đặt gần nhất khi nào? | Valid Booking | `MAX(booking_date)` | Date | `NULL` |
| `favorite_hotel_id` | Hay đến khách sạn nào? | Valid Booking | `hotel_id` có nhiều booking nhất (đồng hạng: `MIN(hotel_id)`) | Integer | `NULL` |

Feature dẫn xuất (định nghĩa đầy đủ trong tài liệu Customer Feature Dataset):

- `days_since_last_booking = as_of_date − last_booking_date` (Integer, `NULL` nếu không có Valid Booking).
- `avg_spending = total_revenue ÷ số booking completed` (Decimal, `NULL` nếu không có Revenue-Eligible Booking).
- `favorite_location` dẫn xuất từ `hotel.city` của `favorite_hotel_id`.

---

## 3. Ví dụ tính thủ công (một khách hàng)

Giả sử:

```text
as_of_date    = 27/07/2026
base_currency = VND
exchange_rate = 1 USD = 25.000 VND
```

Khách hàng M có các booking:

| booking.id | status | booking_date | check_in | hotel_id | total_amount | currency |
|---|---|---|---|---:|---:|---|
| 501 | completed | 01/03/2026 | 10/03/2026 | 10 | 200 | USD |
| 502 | completed | 15/05/2026 | 20/05/2026 | 10 | 3.000.000 | VND |
| 503 | confirmed | 15/07/2026 | 22/07/2026 | 5 | 1.000.000 | VND |
| 504 | cancelled | 05/02/2026 | 12/02/2026 | 5 | 500.000 | VND |
| 505 | pending | 25/07/2026 | 05/08/2026 | 7 | 800.000 | VND |

Phân loại:

- **Valid Booking:** 501, 502, 503 (504 đã hủy; 505 có `check_in` tương lai).
- **Revenue-Eligible:** 501, 502 (chỉ `completed`).

Kết quả:

```text
booking_count           = 3                         (501, 502, 503)

total_revenue           = 200 × 25.000 + 3.000.000
                        = 5.000.000 + 3.000.000
                        = 8.000.000 VND             (chỉ 501, 502)

first_booking_date      = MIN(01/03, 15/05, 15/07)  = 01/03/2026
last_booking_date       = MAX(01/03, 15/05, 15/07)  = 15/07/2026
days_since_last_booking = 27/07 − 15/07             = 12 ngày

favorite_hotel_id       = hotel 10 (2 booking) so với hotel 5 (1 booking)
                        = 10
```

---

## 4. Câu hỏi nghiệp vụ Sprint Book (§5)

| Câu hỏi | Metric trả lời |
|---|---|
| Khách hàng là ai? | Customer Profile (`S1-C360-02`, ngoài phạm vi tài liệu này) |
| Đã từng đặt phòng chưa? | `booking_count > 0` |
| Đã đến khách sạn nào? | `favorite_hotel_id` (và lịch sử booking) |
| Tổng doanh thu? | `total_revenue` |
| Lần đặt gần nhất? | `last_booking_date`, `days_since_last_booking` |
| Có phải khách hàng thân thiết không? | **Chưa có metric bắt buộc trong Sprint 1** — xem Mục 5 |

**Về câu "khách hàng thân thiết":** các field bắt buộc của Sprint 1 chưa cung cấp signal loyalty tường minh. Theo phạm vi Sprint 1, signal loyalty được **hoãn sang Sprint 2** (Customer Score / Segmentation). Sprint 1 **không** tự đặt ngưỡng loyalty production.

---

## 5. Các quyết định chờ Lead phê duyệt

Tổng hợp các điểm cần Lead chốt từ các tài liệu chi tiết:

| # | Quyết định | Đề xuất | Tài liệu |
|---|---|---|---|
| 1 | `booking_count` đếm cả `pending`/`confirmed` hay chỉ `completed`? | Đếm cả `pending`, `confirmed`, `completed` (Valid Booking) | Total Booking |
| 2 | Nguồn doanh thu: `booking.total_amount` hay `transaction.amount`? | `booking.total_amount` cho Sprint 1 | Total Revenue |
| 3 | Đơn vị tiền tệ chuẩn và nguồn tỷ giá quy đổi? | `VND`, tỷ giá trong file cấu hình | Total Revenue |
| 4 | Mốc thời gian First/Last: `booking_date` hay `check_in`? | `booking_date` | First/Last Booking Date |
| 5 | Tiêu chí Favorite Hotel: số lượng booking hay doanh thu? | Số lượng booking; đồng hạng chọn `MIN(hotel_id)` | Favorite Hotel |
| 6 | Xử lý câu "khách hàng thân thiết" | Hoãn sang Sprint 2 | Tài liệu này (Mục 4) |

---

## 6. Tiêu chí nghiệm thu

- [x] Tổng hợp định nghĩa của bốn metric (Total Booking, Total Revenue, First/Last Booking Date, Favorite Hotel).
- [x] Mỗi metric ghi rõ công thức, tập booking, kiểu dữ liệu, giá trị khi không có booking.
- [x] Có ví dụ tính thủ công trên một khách hàng, bao trùm booking đã hủy và booking tương lai.
- [x] Trả lời các câu hỏi nghiệp vụ Sprint Book §5, nêu rõ câu loyalty được hoãn.
- [x] Liệt kê tập trung các quyết định chờ Lead phê duyệt.
- [ ] Lead phê duyệt toàn bộ định nghĩa Business Metrics.

---

## 7. Danh mục tài liệu chi tiết

| Metric | Tài liệu |
|---|---|
| Phạm vi booking | [valid_booking_scope.md](valid_booking_scope.md) |
| Total Booking | [total_booking.md](total_booking.md) |
| Total Revenue | [total_revenue.md](total_revenue.md) |
| First / Last Booking Date | [first_last_booking_date.md](first_last_booking_date.md) |
| Favorite Hotel | [favorite_hotel.md](favorite_hotel.md) |
