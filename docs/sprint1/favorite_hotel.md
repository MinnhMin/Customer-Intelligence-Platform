# Định nghĩa metric Favorite Hotel

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Định nghĩa Business Metrics (phần: Favorite Hotel) |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Reviewer** | Cao Đặng Quốc Vương (Lead) — phê duyệt tiêu chí xếp hạng và quy tắc phân định đồng hạng |
| **Trạng thái** | **ĐỀ XUẤT** — chờ Lead phê duyệt |
| **Phụ thuộc** | [Định nghĩa Booking hợp lệ](valid_booking_scope.md) |
| **Nguồn** | Sprint Book §5, §6, §12 Demo 4 · `contracts/booking.py` · `contracts/hotel.py` · `docs/metric_definitions.md` |

> Trả lời các câu hỏi nghiệp vụ:
>
> - *Khách hàng thường đặt những khách sạn nào?*
> - *Khách sạn yêu thích của khách hàng được xác định như thế nào?* (Demo 4)

---

## 1. Định nghĩa

**Favorite Hotel (`favorite_hotel_id`)** là **khách sạn có số lượng Booking hợp lệ lớn nhất của một khách hàng**.

**Tập booking áp dụng:** **Booking hợp lệ (Valid Booking)** theo tài liệu **Định nghĩa Booking hợp lệ**, tức là booking đồng thời thỏa mãn:

- `status ∈ {pending, confirmed, completed}`
- `check_in <= as_of_date`

Mỗi khách sạn được nhận diện duy nhất bằng `hotel_id`.

> Metric lưu giá trị `favorite_hotel_id`; tên khách sạn được lấy thông qua bảng Hotel khi hiển thị.

---

## 2. Tiêu chí xếp hạng

| Tiêu chí | Ý nghĩa |
|---|---|
| Số lượng booking | Đếm số Booking hợp lệ theo từng `hotel_id`, chọn hotel có số lượng lớn nhất |
| Tổng doanh thu | Cộng doanh thu theo từng `hotel_id`, chọn hotel có tổng doanh thu lớn nhất |

### Đề xuất

Xếp hạng theo **số lượng Booking hợp lệ**.

**Cơ sở nghiệp vụ**

- "Khách sạn yêu thích" phản ánh **tần suất lựa chọn** của khách hàng, vì vậy số lượng booking là tiêu chí trực tiếp và dễ giải thích.
- Phù hợp với `metric_definitions.md` và implementation hiện tại trong `metrics.py`.

> **Cần Lead phê duyệt:** sử dụng tiêu chí **số lượng booking** hay **tổng doanh thu**.

---

## 3. Quy tắc phân định khi đồng hạng

Nếu nhiều khách sạn có cùng số lượng Booking hợp lệ lớn nhất, áp dụng quy tắc phân định để bảo đảm kết quả **xác định (deterministic)**.

```text
favorite_hotel_id
    = hotel_id có số lượng Booking hợp lệ lớn nhất

Nếu có nhiều hotel đồng hạng:

favorite_hotel_id
    = MIN(hotel_id)
```

**Cơ sở nghiệp vụ**

- Bảo đảm mỗi khách hàng luôn có đúng một giá trị `favorite_hotel_id`.
- Kết quả có thể tái lập giữa các lần chạy pipeline.
- Phù hợp với implementation hiện tại trong `metrics.py`.

---

## 4. Giá trị đặc biệt

| Trường hợp | Cách xử lý |
|---|---|
| Khách không có Booking hợp lệ | `favorite_hotel_id = NULL` |
| Booking tham chiếu `hotel_id` không tồn tại trong dữ liệu Hotel | Booking vẫn thuộc Booking hợp lệ nhưng không thể ánh xạ sang khách sạn; không sử dụng booking này để xác định `favorite_hotel_id` và ghi nhận Data Quality Issue |

**Cơ sở nghiệp vụ**

Một booking tham chiếu đến khách sạn không tồn tại không đủ thông tin để xác định Favorite Hotel và phản ánh lỗi dữ liệu cần được xử lý ở bước Data Quality.

---

## 5. Ví dụ kiểm tra thủ công

Giả sử:

```text
as_of_date = 27/07/2026
```

Khách hàng W có các booking:

| booking.id | status | hotel_id | Booking hợp lệ? |
|---|---|---:|:---:|
| 401 | completed | 10 | Hợp lệ |
| 402 | confirmed | 10 | Hợp lệ |
| 403 | completed | 5 | Hợp lệ |
| 404 | completed | 5 | Hợp lệ |
| 405 | completed | 7 | Hợp lệ |
| 406 | cancelled | 5 | Không hợp lệ |

Đếm số Booking hợp lệ theo `hotel_id`:

```text
hotel_id 10 : 2 booking
hotel_id 5  : 2 booking
hotel_id 7  : 1 booking
```

Hai khách sạn `10` và `5` đồng hạng:

```text
favorite_hotel_id
    = MIN(10, 5)
    = 5
```

---

## 6. Tiêu chí nghiệm thu

- [x] Định nghĩa rõ tập Booking hợp lệ được sử dụng.
- [x] Tiêu chí xếp hạng được xác định.
- [x] Quy tắc phân định đồng hạng được mô tả rõ ràng và có ví dụ minh họa.
- [x] Quy định giá trị khi không có Booking hợp lệ (`NULL`) và khi tham chiếu khách sạn không tồn tại.
- [ ] Lead phê duyệt tiêu chí xếp hạng.
- [ ] Kết quả kiểm tra thủ công khớp với kết quả hệ thống sau khi có dữ liệu.
- [ ] Lead phê duyệt tài liệu.

---

## 7. Quan hệ với các metric khác

| Metric / Feature | Quan hệ |
|---|---|
| `favorite_hotel_id` | Khách sạn có số lượng Booking hợp lệ lớn nhất |
| `favorite_location` | Dẫn xuất từ `hotel.city` của `favorite_hotel_id` (định nghĩa trong tài liệu Customer Feature Dataset) |
| `booking_count` | Cùng sử dụng tập Booking hợp lệ |

---

## 8. Tóm tắt định nghĩa

```text
Valid Booking
    = status ∈ {pending, confirmed, completed}
      AND check_in <= as_of_date

favorite_hotel_id
    = hotel_id có số lượng Valid Booking lớn nhất

Nếu có nhiều hotel đồng hạng:

favorite_hotel_id
    = MIN(hotel_id)

Nếu khách không có Valid Booking:

favorite_hotel_id
    = NULL
```