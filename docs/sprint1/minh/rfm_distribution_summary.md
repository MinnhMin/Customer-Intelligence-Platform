# Phân bố điểm RFM — S1-ANL-04

| Field | Value |
|---|---|
| **Task** | `S1-ANL-04` — Gối đầu Sprint 2 |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Nguồn dữ liệu** | 17 fixture kiểm thử `S1-ANL-03` (20 customer) — **KHÔNG phải dữ liệu thật** |
| **Mục đích** | Bảng phân bố này gửi cho Lead (Vương) làm căn cứ chốt ngưỡng Business Rule cho Customer Score (Gold/Silver/Bronze) ở Option 2 / Sprint 2 Epic 2 |

> **Lưu ý quan trọng:** Toàn bộ số liệu bên dưới dựa trên 17 case fixture nhân tạo dùng để kiểm thử metric. Phân bố này **chưa đủ để đặt ngưỡng production** — cần chạy lại trên dữ liệu thật từ Team A trước khi Sprint 2 chốt Business Rule.

**Tái lập:**

```powershell
$env:PYTHONPATH = "src"
$env:PYTHONIOENCODING = "utf-8"
python docs/sprint1/minh/verification/rfm_calculator.py
Remove-Item Env:PYTHONPATH, Env:PYTHONIOENCODING
```

---

## 1. Kết quả phân bố (20 customer từ 17 case fixture)

### R Score (Recency — thời gian gần nhất đặt phòng)

| r_score | Ý nghĩa | Số customer |
|:---:|---|:---:|
| 5 | <= 30 ngày | 2 |
| 4 | 31 - 90 ngày | 16 |
| 3 | 91 - 180 ngày | 0 |
| 2 | 181 - 365 ngày | 0 |
| 1 | > 365 ngày / null (chưa đặt) | 2 |

### F Score (Frequency — số lần đặt phòng)

| f_score | Ý nghĩa | Số customer |
|:---:|---|:---:|
| 5 | >= 6 booking | 1 |
| 4 | 4 - 5 booking | 0 |
| 3 | 2 - 3 booking | 8 |
| 2 | 1 booking | 9 |
| 1 | 0 booking | 2 |

### M Score (Monetary — tổng chi tiêu USD)

| m_score | Ý nghĩa | Số customer |
|:---:|---|:---:|
| 5 | > 500.00 USD | 0 |
| 4 | 200.01 - 500.00 USD | 0 |
| 3 | 50.01 - 200.00 USD | 4 |
| 2 | 0.01 - 50.00 USD | 10 |
| 1 | = 0 USD | 6 |

### RFM Code phổ biến nhất (top 9)

| rfm_code | Số customer | Giải nghĩa (R/F/M) |
|:---:|:---:|---|
| `R4F2M2` | 6 | Recency tốt, Frequency trung bình, Monetary thấp |
| `R4F3M2` | 3 | Recency tốt, Frequency khá, Monetary thấp |
| `R4F2M1` | 3 | Recency tốt, Frequency trung bình, Monetary = 0 |
| `R5F3M3` | 2 | Recency rất tốt, Frequency - Monetary trung bình |
| `R4F3M1` | 2 | Recency tốt, Frequency khá, Monetary = 0 |
| `R1F1M1` | 1 | Dormant — chưa có booking và doanh thu |
| `R4F3M3` | 1 | Recency tốt, Frequency - Monetary trung bình |
| `R4F5M2` | 1 | Recency tốt, Frequency cao, Monetary thấp |
| `R1F1M3` | 1 | Chưa đặt phòng nhưng có doanh thu (D3 case 17) |

### RFM Sum (tổng điểm 3..15)

| rfm_sum | Số customer |
|:---:|:---:|
| 3 | 1 |
| 5 | 1 |
| 7 | 3 |
| 8 | 8 |
| 9 | 3 |
| 10 | 1 |
| 11 | 3 |

---

## 2. Nhận xét & Gợi ý ngưỡng cho Lead

Dựa trên phân bố fixture (có tính hạn chế về mẫu nhỏ), bước đầu có thể gợi ý ngưỡng cho Lead xem xét:

| Hướng gợi ý | rfm_sum | Nhóm khách hàng |
|---|:---:|---|
| **Gold** | 10 - 15 | Chi tiêu cao, đặt thường xuyên, gần đây |
| **Silver** | 7 - 9 | Khách trung bình, có tiềm năng nâng hạng |
| **Bronze** | 3 - 6 | Khách mới hoặc không hoạt động |

> Đây chỉ là **gợi ý sơ bộ** dựa trên fixture nhân tạo. Lead cần chốt ngưỡng chính thức sau khi có phân bố từ dữ liệu thật Team A.

---

## 3. Case đặc biệt cần Lead chú ý

**`rfm_code = "R1F1M3"` (case 17 — Booking tương lai đã thanh toán):**
- `r_score = 1` (chưa có booking trong Booking Count Scope)
- `m_score = 3` (total_revenue = "120.00" — đã thu tiền thật)
- Đây là hệ quả trực tiếp của **Quyết định D3 / Hướng B** đã chốt trong Sprint 1.
- Ở Sprint 2, khi thiết kế Segmentation, Lead cần quyết định khách hàng này thuộc segment nào.
