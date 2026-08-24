# Định nghĩa metric Favorite Hotel

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Favorite Hotel |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương |
| **Trạng thái** | **ĐÃ CHỐT** — implementation và test đã đồng bộ |

## Định nghĩa

`favorite_hotel_id` là hotel có số booking `completed` nhiều nhất của Customer:

```text
status = completed
AND booking_date <= as_of_date
```

Xếp hạng theo số lượng booking, không theo doanh thu. Nếu hòa, chọn `MIN(hotel_id)`.

```text
favorite_hotel_id
    = hotel_id có COUNT(DISTINCT booking.id) lớn nhất trong Booking `completed`
```

Nếu Customer không có Booking `completed` hợp lệ, trả `null`.

`favorite_location` được dẫn xuất từ `Hotel.city` của `favorite_hotel_id`. Nếu hotel không tồn tại, trả `favorite_hotel_id` theo booking nhưng ghi Data Quality Issue và `favorite_location = null`.

## Chuẩn hóa `favorite_location`

Quy tắc chuẩn hóa tên địa danh, áp dụng sau khi lấy được `Hotel.city`:

1. Cắt khoảng trắng đầu và cuối chuỗi (`trim`).
2. Giữ nguyên chữ hoa/chữ thường và dấu tiếng Việt đúng như `Hotel.city` trả về.
3. Không gộp biến thể, không bỏ dấu, không đổi sang `Title Case`.

Giá trị đầu ra:

| `Hotel.city` | `favorite_location` | Ghi chú |
|---|---|---|
| `" Da Nang "` | `"Da Nang"` | Chỉ cắt khoảng trắng |
| `"Đà Nẵng"` | `"Đà Nẵng"` | Giữ dấu; **không** gộp với `"Da Nang"` |
| `"da nang"` | `"da nang"` | Giữ nguyên chữ thường |
| `null` | `null` | Ghi Data Quality Issue `favorite_hotel_city_missing` |
| `""` hoặc chỉ khoảng trắng | `null` | Ghi Data Quality Issue `favorite_hotel_city_missing` |
| Hotel không ánh xạ được | `null` | Ghi Data Quality Issue `favorite_hotel_unmapped` |

`Hotel.city = null` **là giá trị hợp lệ** theo contract Team A: `contracts/hotel.py` khai `city: str | None`, nên bản ghi parse được và lần chạy tiếp tục bình thường. Nhưng hợp lệ ở tầng contract **không** có nghĩa là đủ dữ liệu để dẫn xuất địa điểm. Vì vậy `null`, chuỗi rỗng và chuỗi chỉ có khoảng trắng được xử lý **giống hệt nhau**: giữ nguyên `favorite_hotel_id`, đặt `favorite_location = null`, và ghi đúng **một** Data Quality Issue `favorite_hotel_city_missing` cho khách đó.

Ba tình huống dưới đây khác nhau, đừng gộp:

| Tình huống | Hotel parse được? | Lần chạy | Ghi nhận |
|---|:---:|---|---|
| `city = null` / rỗng / khoảng trắng | Có | Chạy tiếp | `favorite_hotel_city_missing` |
| `favorite_hotel_id` không có bản ghi Hotel | — | Chạy tiếp | `favorite_hotel_unmapped`, **không** kèm event city |
| Key `city` vắng hoặc sai kiểu | **Không** | **Dừng trước khi publish** | `parse_errors["/hotels"]`, xem [Team A Contract và Data Dictionary](../vuong020304/team_a_contract_data_dictionary.md) |

Khách không có `favorite_hotel_id` thì `favorite_location` cũng là `null`, nhưng **không** sinh Data Quality Issue: không có khách sạn nào để báo lỗi.

Đây là quyết định **tạm cho Sprint 1** (quyết định #12 trong [Business Definition](business_definition.md)). Sprint 1 chưa gộp biến thể địa danh vì chưa khảo sát phân bố `Hotel.city` trên dữ liệu thật; gộp sớm có rủi ro nhập nhầm hai địa danh khác nhau. Khảo sát phân bố được thực hiện ở `S1-ANL-03`, quy tắc gộp được xem xét lại ở Sprint 2 khi `favorite_location` bắt đầu dùng cho segmentation.

## Ví dụ

| Booking | Status | Hotel | Tính? |
|---:|---|---:|:---:|
| 401 | `completed` | 10 | Có |
| 402 | `completed` | 10 | Có |
| 403 | `completed` | 5 | Có |
| 404 | `confirmed` | 5 | Không |
| 405 | `cancelled` | 5 | Không |

Hotel `10` có 2 booking completed, hotel `5` có 1; kết quả là `favorite_hotel_id = 10`.

Nếu hotel `10` và `5` cùng có 2 booking completed, kết quả là `favorite_hotel_id = 5`.

## Tiêu chí nghiệm thu

- [x] Chỉ dùng Booking `completed`.
- [x] Xếp hạng theo số lượng booking.
- [x] Hòa chọn `MIN(hotel_id)`.
- [x] Không có booking completed trả `null`.
- [x] `favorite_location` lấy từ `Hotel.city`.
- [x] Lead đã phê duyệt.
