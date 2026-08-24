# Khảo sát phân bố dữ liệu

| Field | Value |
|---|---|
| **Task** | `S1-ANL-03` bước 6 — gộp ghi chú `N7` (Data Analysis) |
| **Owner** | Nguyễn Tuấn Minh |
| **Tài liệu chính** | [Nhật ký kiểm tra metric](metric_verification_log.md) |

Hai mục tiêu:

1. Phân bố `Hotel.city` — căn cứ siết quy tắc chuẩn hóa (quyết định #12) ở Sprint 2.
2. Phân bố `booking_count` / `total_revenue` — căn cứ đặt ngưỡng segmentation Sprint 2.

Chạy trên `team-b-api-contract/mock-data`: 5 customer, 3 hotel, 4 booking, 3 transaction.

**Tái lập (PowerShell):**

```powershell
$env:PYTHONPATH = "src"
python docs/sprint1/minh/verification/distribution_survey.py
Remove-Item Env:PYTHONPATH
```

---

# 1. Phân bố `Hotel.city`

3 hotel, 3 giá trị phân biệt:

| Số hotel | `city` |
|---:|---|
| 1 | `"Ho Chi Minh City"` |
| 1 | `"Da Nang"` |
| 1 | `"Hanoi"` |

Không giá trị nào có khoảng trắng thừa hoặc rỗng.

**Dò biến thể** bằng khóa gộp giả định (bỏ dấu + hạ chữ thường + trim): **không phát hiện biến thể nào**. Quy tắc `trim`-only của quyết định #12 chưa gây gộp nhầm trên dữ liệu hiện có.

**Nhưng kết luận này yếu và phải nói rõ khi bàn giao.** 3 hotel là mẫu quá nhỏ để kết luận về quy tắc chuẩn hóa. Đáng chú ý là mock đã dùng `"Hanoi"` (một từ) — trong khi `"Ha Noi"` và `"Hà Nội"` đều là cách viết thông dụng cho cùng địa danh. Chỉ cần Team A thêm một hotel ghi `"Ha Noi"` là có ngay biến thể đầu tiên.

**Đề xuất Sprint 2:** chạy lại khảo sát này khi có dữ liệu thật; chỉ siết quy tắc gộp sau khi thấy phân bố đủ lớn. Giữ nguyên `trim`-only ở Sprint 1 là lựa chọn đúng — gộp sớm trên 3 mẫu có rủi ro nhập nhầm hai địa danh khác nhau.

---

# 2. Phân bố feature trên 5 customer

| `booking_count` | Số customer |
|---:|---:|
| 0 | 4 |
| 1 | 1 |

| Chỉ số | Giá trị |
|---|---|
| `total_revenue` nhỏ nhất | `0` |
| `total_revenue` lớn nhất | `720.00` |
| Có doanh thu > 0 | 2/5 customer |
| Trung vị (chỉ tính > 0) | `420.00` |
| `avg_spending` có giá trị | 2/5 customer |
| `favorite_location` có giá trị | 1/5 customer — `"Da Nang"` |

Phân bố quá thưa để đặt ngưỡng segmentation. **Chưa đủ căn cứ cho `B-02` Customer Score** — cần dữ liệu thật hoặc mock lớn hơn. Ghi lại đây làm điều kiện tiên quyết cho Sprint 2.

---

# 3. D3 đã chốt — customer có doanh thu nhưng `booking_count = 0`

Khảo sát lộ ra tổ hợp giá trị đã được bổ sung vào case 17:

| customer | `booking_count` | `total_revenue` | `avg_spending` | `first_booking_date` | `favorite_hotel_id` |
|---:|---:|---|---|---|---|
| **1** | **`0`** | **`"120.00"`** | **`"120.00"`** | `null` | `null` |

Dữ liệu gốc:

```
Booking 1       customer 1   confirmed   booking_date = 2026-08-01   ← SAU as_of_date
Transaction 1   booking 1    paid        120.00 USD
                             created_at  = 2026-07-23T00:00:00Z      ← TRƯỚC cutoff
```

## 3.1 Nguyên nhân

Hai phạm vi dùng hai điều kiện thời gian độc lập:

| Phạm vi | Điều kiện thời gian | Kết quả với booking 1 |
|---|---|---|
| Booking Count Scope | `booking_date ≤ as_of_date` | `2026-08-01 > 2026-07-23` → **loại** |
| Paid Transaction Scope | `created_at < cutoff` **và** parent tồn tại, không `cancelled` | parent tồn tại ✓ → **nhận** |

Paid Transaction Scope chỉ đòi Booking cha **tồn tại và không `cancelled`** — **không** đòi Booking cha phải nằm trong Booking Count Scope. Nên một booking đặt trước cho tương lai, đã thanh toán, sẽ đóng góp doanh thu trong khi bản thân nó chưa được đếm.

## 3.2 Diễn giải nghiệp vụ

Code làm **đúng** theo scope. Tài liệu cũ diễn đạt sai ý nghĩa của
`booking_count`: customer 1 chưa có Booking `confirmed`/`completed` được tính
đến `as_of_date`, nhưng đã đặt phòng và trả 120 USD. Dashboard không được suy
diễn từ `booking_count = 0` rằng khách chưa từng đặt phòng.

## 3.3 Quyết định hướng B

| Hướng | Nội dung | Đánh đổi |
|---|---|---|
| A | Paid Transaction Scope đòi thêm Booking cha ∈ Booking Count Scope | Doanh thu khớp booking, nhưng tiền đã thu thật bị loại khỏi báo cáo |
| **B** | Giữ số liệu, ghi rõ trong tài liệu rằng `booking_count = 0` **không** đồng nghĩa "chưa từng đặt phòng"; sửa bảng §5 | Rẻ nhất, không đổi số liệu giữa sprint; câu hỏi nghiệp vụ phải diễn đạt lại |
| C | Thêm feature riêng cho booking tương lai (`future_booking_count`) | Rõ nghĩa nhất, nhưng mở rộng contract đã bàn giao |

**ĐÃ CHỐT — hướng B.** Giữ số liệu hiện tại và sửa câu hỏi nghiệp vụ thành
"Có Booking `confirmed`/`completed` được tính đến `as_of_date` không?".
`booking_count = 0` không đồng nghĩa Customer chưa từng đặt phòng. Cân nhắc
hướng C (`future_booking_count`) ở Sprint 2 khi contract được phép mở rộng.

## 3.4 Bài học về bộ case

Bộ case trước case 17 đều đặt `booking_date ≤ as_of_date` nên không case nào
chạm tổ hợp này.

Bộ case xây từ bảng quyết định chỉ phủ được điều tài liệu **đã nói**; tổ hợp mà tài liệu **chưa nghĩ tới** phải nhờ dữ liệu thật mới lộ ra. Đây chính là lý do bước khảo sát tồn tại — nếu bỏ qua, D3 sẽ đi thẳng vào Sprint 2 mà không ai biết.

Case 17 đã bổ sung để kiểm tổ hợp này: Booking `confirmed` có `booking_date`
sau `as_of_date`, kèm Transaction `paid` trước cutoff. Kỳ vọng
`booking_count=0`, `total_revenue="120.00"`, `avg_spending="120.00"`.
