# Định nghĩa metric First / Last Booking Date

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Định nghĩa Business Metrics (phần: First / Last Booking Date) |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Reviewer** | Cao Đặng Quốc Vương (Lead) — phê duyệt mốc thời gian sử dụng cho metric và feature `days_since_last_booking` |
| **Trạng thái** | **ĐỀ XUẤT** — chờ Lead phê duyệt |
| **Phụ thuộc** | [Định nghĩa Booking hợp lệ](valid_booking_scope.md) |
| **Nguồn** | Sprint Book §5, §6 · `contracts/booking.py` · `docs/metric_definitions.md` |

> Trả lời các câu hỏi nghiệp vụ:
>
> - *Khách hàng đặt phòng lần đầu tiên khi nào?*
> - *Khách hàng đặt phòng gần nhất khi nào?*

---

## 1. Định nghĩa

- **First Booking Date (`first_booking_date`)** là **ngày đặt phòng sớm nhất** trong tập **Booking hợp lệ (Valid Booking)** của một khách hàng.
- **Last Booking Date (`last_booking_date`)** là **ngày đặt phòng muộn nhất** trong tập **Booking hợp lệ (Valid Booking)** của một khách hàng.

**Tập booking áp dụng:** **Booking hợp lệ (Valid Booking)** theo tài liệu **Định nghĩa Booking hợp lệ**, tức là booking đồng thời thỏa mãn:

- `status ∈ {pending, confirmed, completed}`
- `check_in <= as_of_date`

---

## 2. Mốc thời gian sử dụng

Contract của Team A cung cấp nhiều field ngày trên booking. Hai field liên quan:

| Field | Ý nghĩa |
|---|---|
| `booking_date` | Ngày khách thực hiện hành động đặt phòng |
| `check_in` | Ngày khách bắt đầu kỳ lưu trú |

### Đề xuất

Sử dụng **`booking_date`** làm mốc thời gian cho **cả** `first_booking_date` và `last_booking_date`.

**Cơ sở nghiệp vụ**

- Hai metric mô tả **lịch sử đặt phòng** của khách hàng, vì vậy `booking_date` phản ánh đúng ngữ nghĩa của "lần đặt đầu tiên" và "lần đặt gần nhất".
- Sử dụng cùng một field cho cả hai metric giúp bảo đảm tính nhất quán và tránh mâu thuẫn trong phân tích.

> Việc lựa chọn `booking_date` hay `check_in` phụ thuộc vào mục tiêu phân tích:
>
> - `booking_date` phản ánh **hành vi đặt phòng** của khách hàng.
> - `check_in` phản ánh **thời điểm khách bắt đầu lưu trú**.
>
> Tài liệu này đề xuất sử dụng `booking_date` vì các metric nhằm mô tả lịch sử đặt phòng.

> **Cần Lead phê duyệt:** lựa chọn `booking_date` hay `check_in` làm mốc thời gian chính thức. Nếu Lead phê duyệt `booking_date`, implementation trong `metrics.py` cần được cập nhật để thống nhất với định nghĩa của tài liệu này.

---

## 3. Công thức

```text
first_booking_date
    = MIN( booking_date(b) )
      với mọi booking b thuộc Booking hợp lệ của khách

last_booking_date
    = MAX( booking_date(b) )
      với mọi booking b thuộc Booking hợp lệ của khách
```

Trong đó:

- `b` là một booking.
- `booking_date(b)` là ngày đặt phòng của booking `b`.

| Thuộc tính | Giá trị |
|---|---|
| **Kiểu dữ liệu** | Date |
| **Khi khách không có Booking hợp lệ** | `first_booking_date = NULL` và `last_booking_date = NULL` |

---

## 4. `as_of_date` và `days_since_last_booking`

**`as_of_date`** là **mốc thời gian chụp dữ liệu của mỗi lần chạy pipeline**, được sử dụng để tính các metric theo thời gian. Cùng một `as_of_date` giúp bảo đảm kết quả có thể tái lập.

Feature `days_since_last_booking` được dẫn xuất từ `last_booking_date`.

```text
days_since_last_booking
    = số ngày giữa as_of_date và last_booking_date
      khi last_booking_date khác NULL

    = NULL
      khi khách không có Booking hợp lệ
```

(Tương đương `DATEDIFF(day, last_booking_date, as_of_date)` trong SQL.)

| Thuộc tính | Giá trị |
|---|---|
| **Kiểu dữ liệu** | Integer (số ngày) |
| **Khi khách không có Booking hợp lệ** | `NULL` |

> Định nghĩa đầy đủ của `days_since_last_booking` sẽ được mô tả trong tài liệu **Customer Feature Dataset**. Tài liệu này chỉ xác định mốc `as_of_date` và quan hệ giữa feature với `last_booking_date`.

---

## 5. Quy tắc nhất quán

- Với mỗi khách hàng, luôn có:

```text
first_booking_date <= last_booking_date
```

- Nếu khách chỉ có **một** Booking hợp lệ:

```text
first_booking_date = last_booking_date
```

- Mỗi khách hàng chỉ có duy nhất **một** giá trị `first_booking_date` và **một** giá trị `last_booking_date`.

---

## 6. Ví dụ kiểm tra thủ công

Giả sử:

```text
as_of_date = 27/07/2026
```

Khách hàng Z có các booking sau:

| booking.id | status | booking_date | check_in | Booking hợp lệ? |
|---|---|---|---|:---:|
| 301 | completed | 01/03/2026 | 10/03/2026 | Có |
| 302 | confirmed | 15/07/2026 | 20/07/2026 | Có |
| 303 | cancelled | 05/02/2026 | 12/02/2026 | Không (đã hủy) |
| 304 | pending | 25/07/2026 | 05/08/2026 | Không (check_in_tương_lai) |

Chỉ hai booking `301` và `302` thuộc **Booking hợp lệ**.

```text
first_booking_date
    = MIN(01/03/2026, 15/07/2026)
    = 01/03/2026

last_booking_date
    = MAX(01/03/2026, 15/07/2026)
    = 15/07/2026

days_since_last_booking
    = 27/07/2026 − 15/07/2026
    = 12 ngày
```

---

## 7. Tiêu chí nghiệm thu

- [x] Định nghĩa rõ tập Booking hợp lệ được sử dụng.
- [x] Mốc thời gian được xác định và áp dụng thống nhất cho cả hai metric.
- [x] Công thức `MIN` và `MAX` được phát biểu rõ ràng.
- [x] Quy định kiểu dữ liệu và giá trị khi không có Booking hợp lệ (`NULL`).
- [x] Quy tắc nhất quán giữa `first_booking_date` và `last_booking_date` được xác định.
- [x] Xác định `as_of_date` làm cơ sở cho `days_since_last_booking`.
- [ ] Lead phê duyệt mốc thời gian (`booking_date` hoặc `check_in`).
- [ ] Kết quả kiểm tra thủ công khớp với kết quả hệ thống sau khi có dữ liệu.
- [ ] Lead phê duyệt tài liệu.

---

## 8. Quan hệ với các metric khác

| Metric | Quan hệ |
|---|---|
| `first_booking_date` | `MIN(booking_date)` trên Booking hợp lệ |
| `last_booking_date` | `MAX(booking_date)` trên Booking hợp lệ |
| `days_since_last_booking` | Dẫn xuất từ `last_booking_date` và `as_of_date` |
| `booking_count` | Cùng sử dụng tập Booking hợp lệ |

---

## 9. Tóm tắt định nghĩa

```text
Valid Booking
    = status ∈ {pending, confirmed, completed}
      AND check_in <= as_of_date

first_booking_date
    = MIN( booking_date(b) )
      với mọi booking b thuộc Valid Booking của khách

last_booking_date
    = MAX( booking_date(b) )
      với mọi booking b thuộc Valid Booking của khách

days_since_last_booking
    = số ngày giữa as_of_date và last_booking_date
      (NULL nếu không có Valid Booking)
```