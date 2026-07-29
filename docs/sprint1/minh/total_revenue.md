# Định nghĩa metric Total Revenue

| Field | Value |
|---|---|
| **Task** | `S1-ANL-01` — Total Revenue |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương; Nguyễn Khánh Toàn |
| **Trạng thái** | **ĐÃ CHỐT** — implementation và test cần đồng bộ |

## Định nghĩa

`total_revenue` là tổng tiền thực thu của Customer từ các Transaction có:

```text
status = paid
AND created_at < 00:00:00 UTC+07:00 ngày kế tiếp as_of_date
AND currency = USD
AND booking_id trỏ tới Booking tồn tại, không ở trạng thái cancelled
```

Transaction được nối tới Customer qua:

```text
Transaction.booking_id
    -> Booking.id (phải tồn tại, không cancelled)
    -> Booking.customer_id
```

```text
total_revenue = SUM(Transaction.amount)
```

`Booking.total_amount` không phải nguồn chính thức của `total_revenue`.

| Thuộc tính | Giá trị |
|---|---|
| Kiểu dữ liệu | Decimal |
| Đơn vị | USD |
| Không có Transaction `paid` hợp lệ | `0` |

## Transaction status

| Status | Tính revenue? |
|---|:---:|
| `paid` | Có |
| `pending` | Không |
| `failed` | Không |
| `refunded` | Không |

Với contract hiện tại, `refunded` là trạng thái giao dịch và không tự trừ âm. Việc đối soát event `paid` và `refunded` chỉ thực hiện khi Team A cung cấp transaction history đủ rõ.

## Currency

Sprint 1 chỉ nhận `USD`; không quy đổi sang VND và không dùng exchange rate. Transaction khác `USD` không cộng vào revenue và phải được ghi nhận Data Quality Issue.

## Giá trị bất thường

- Amount không parse được hoặc âm: không cộng, ghi Data Quality Issue.
- `created_at` không có timezone offset: không cộng, ghi Data Quality Issue.
- Amount bằng `0`: giữ là `0`.
- Transaction có `created_at` từ `00:00:00 UTC+07:00` ngày kế tiếp `as_of_date` trở đi: không tính trong snapshot hiện tại.
- Transaction orphan (`booking_id` không map được Booking) hoặc có Booking cha `cancelled`: không cộng revenue, ghi Data Quality Issue.
- Trong cùng một input snapshot, `transaction.id` trùng có cùng đóng góp metric chỉ tính một lần; nếu đóng góp metric xung đột thì cách ly toàn bộ ID. Cả hai trường hợp đều ghi Data Quality Issue và không tự chọn record theo `updated_at`.

## Ví dụ

| Transaction | Booking | Customer | Status | Amount | Currency | Tính? |
|---:|---:|---:|---|---:|---|:---:|
| 1 | 1 | 10 | `paid` | 120.00 | USD | Có |
| 2 | 2 | 10 | `paid` | 720.00 | USD | Có |
| 3 | 4 | 11 | `refunded` | 180.00 | USD | Không |

Customer `10` có `total_revenue = 840.00 USD` nếu cả hai Transaction nằm trước `as_of_date`.

## Avg Spending

```text
avg_spending
    = total_revenue
      / COUNT(DISTINCT booking_id có ít nhất một Transaction paid hợp lệ)
```

Kết quả được làm tròn **2 chữ số thập phân**, chế độ **`ROUND_HALF_UP`**, chỉ áp dụng ở bước cuối sau khi chia; không làm tròn tử số hoặc mẫu số trước. `total_revenue` không làm tròn.

Ví dụ: `total_revenue = 100.00` trên 3 booking cho `33.333...` → `avg_spending = 33.33`. Trường hợp `5.00 / 8 = 0.625` → `0.63`; lưu ý mặc định `ROUND_HALF_EVEN` của Python `Decimal` sẽ cho `0.62`, nên implementation phải khai báo chế độ làm tròn tường minh.

Nếu không có booking nào có Transaction `paid` hợp lệ, `avg_spending = null`.

## Tiêu chí nghiệm thu

- [x] Revenue lấy từ Transaction `paid`.
- [x] Transaction phải trỏ tới Booking tồn tại, không `cancelled`; orphan/hủy ghi nhận Data Quality Issue.
- [x] Có filter thời gian theo biên UTC+07:00 (`created_at < 00:00:00 UTC+07:00` ngày kế tiếp `as_of_date`).
- [x] Chỉ nhận USD, không quy đổi tiền tệ.
- [x] Có quy tắc cho `pending`, `failed`, `refunded`.
- [x] Có công thức `avg_spending` theo booking có Transaction `paid` hợp lệ.
- [x] Lead đã phê duyệt (Data Engineer xác nhận nguồn Transaction khi triển khai).
