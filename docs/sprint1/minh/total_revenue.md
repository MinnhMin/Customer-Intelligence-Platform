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
AND created_at <= as_of_date
AND currency = USD
```

Transaction được nối tới Customer qua:

```text
Transaction.booking_id
    -> Booking.id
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

Sprint 1 chỉ nhận `USD`; không quy đổi sang VND và không dùng exchange rate. Transaction khác `USD` không cộng vào revenue và phải được ghi Data Quality Report.

## Giá trị bất thường

- Amount không parse được hoặc âm: không cộng, ghi Data Quality Issue.
- Amount bằng `0`: giữ là `0`.
- Transaction có `created_at` sau `as_of_date`: không tính snapshot hiện tại.
- Một booking có nhiều Transaction `paid`: cộng từng transaction theo `id` duy nhất; duplicate transaction là Data Quality Issue.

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

Nếu không có booking nào có Transaction `paid` hợp lệ, `avg_spending = null`.

## Tiêu chí nghiệm thu

- [x] Revenue lấy từ Transaction `paid`.
- [x] Có filter `created_at <= as_of_date`.
- [x] Chỉ nhận USD, không quy đổi tiền tệ.
- [x] Có quy tắc cho `pending`, `failed`, `refunded`.
- [x] Có công thức `avg_spending` theo booking đã thanh toán.
- [x] Lead đã phê duyệt (Data Engineer xác nhận nguồn Transaction khi triển khai).
