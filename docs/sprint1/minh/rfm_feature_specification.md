# Đặc tả Kỹ thuật RFM Features (Bonus `S1-ANL-04` — Gối đầu Sprint 2)

| Field | Value |
|---|---|
| **Task** | `S1-ANL-04` — RFM (Recency, Frequency, Monetary) |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Mục đích** | Bonus Sprint 1 — Chuẩn bị sẵn nền tảng RFM để Sprint 2 (Customer Score / Segmentation) triển khai luôn không mất thêm thời gian phân tích lại |
| **Tài liệu căn cứ** | [`business_definition.md`](business_definition.md), [`feature_dataset_contract.md`](feature_dataset_contract.md), [`metric_verification_log.md`](metric_verification_log.md) |

---

## 1. MỤC TIÊU VÀ NGUYÊN TẮC THIẾT KẾ

### 1.1. Mục tiêu
- Kế thừa 100% các metric nền tảng đã tính ở Sprint 1 (`booking_count`, `total_revenue`, `days_since_last_booking`) — không tính lại từ đầu.
- Ánh xạ sang mô hình **RFM (Recency — Frequency — Monetary)** tiêu chuẩn trong phân tích hành vi khách hàng.
- Cung cấp bộ Feature RFM thô (Raw) và điểm số RFM (Score 1–5) làm đầu vào trực tiếp cho **Customer Score (Bonus Option 2 / Sprint 2 Epic 2)** và bài toán **Customer Segmentation (Sprint 2 Epic 1)**.

### 1.2. Nguyên tắc thiết kế
1. **Không phá vỡ Contract Sprint 1:** Các cột RFM mới là cột mở rộng (Extended Columns), không ghi đè hay thay đổi 11 cột feature bắt buộc của Sprint 1.
2. **Kế thừa các Scope đã được Lead phê duyệt:**
   - **Recency & Frequency:** Sử dụng `Booking Count Scope` (`status IN {confirmed, completed}` và `booking_date <= as_of_date`).
   - **Monetary:** Sử dụng `Paid Transaction Scope` (`status = paid`, `currency = USD`, `created_at < cutoff`, parent booking không bị hủy/cách ly).
3. **Quy tắc làm tròn:** `total_revenue` và `avg_spending` giữ nguyên Decimal; `monetary_amount` dùng Decimal; điểm Score là số nguyên `1..5`.

---

## 2. ĐẶC TẢ CÔNG THỨC RFM (FORMULA SPECIFICATION)

Bộ chỉ số RFM gồm 2 tầng: **Tầng Giá trị Thô (Raw RFM Metrics)** và **Tầng Điểm số Phân hạng (RFM Scores 1–5)**.

```text
               ┌──────────────────────────────────────────────┐
               │    Input Metrics (Sprint 1 Baseline)         │
               │  - days_since_last_booking                   │
               │  - booking_count                             │
               │  - total_revenue                             │
               └──────────────────────┬───────────────────────┘
                                      │
                                      ▼
               ┌──────────────────────────────────────────────┐
               │   TẦNG 1: RAW RFM METRICS                    │
               │  • recency_days   = days_since_last_booking  │
               │  • frequency_cnt  = booking_count            │
               │  • monetary_amt   = total_revenue            │
               └──────────────────────┬───────────────────────┘
                                      │
                                      ▼ (Phân ngưỡng Quantile / Rule)
               ┌──────────────────────────────────────────────┐
               │   TẦNG 2: RFM SCORES (Thang điểm 1 - 5)      │
               │  • r_score  (1..5)  [Mới gần nhất = 5]       │
               │  • f_score  (1..5)  [Đặt nhiều nhất = 5]     │
               │  • m_score  (1..5)  [Chi nhiều nhất = 5]     │
               │  • rfm_code = "R5F5M5" / "R1F1M1"            │
               └──────────────────────────────────────────────┘
```

---

### 2.1. Tầng 1 — Raw RFM Metrics (Giá trị thô)

#### A. Recency Raw (`recency_days`)
* **Khái niệm:** Số ngày tính từ ngày đặt phòng gần nhất của khách hàng đến ngày chốt sổ (`as_of_date`).
* **Công thức:** `recency_days = as_of_date - MAX(booking_date)` trên *Booking Count Scope*.
* **Quy tắc Null:** Nếu khách hàng chưa có booking hợp lệ -> `recency_days = null`.
* **Kiểu dữ liệu:** `Integer` (hoặc `null`).

#### B. Frequency Raw (`frequency_cnt`)
* **Khái niệm:** Tổng số booking duy nhất hợp lệ của khách hàng tính đến `as_of_date`.
* **Công thức:** `frequency_cnt = COUNT(DISTINCT booking.id)` trên *Booking Count Scope*.
* **Quy tắc Default:** Nếu khách hàng không có booking -> `frequency_cnt = 0`.
* **Kiểu dữ liệu:** `Integer` (>= 0).

#### C. Monetary Raw (`monetary_amt`)
* **Khái niệm:** Tổng số tiền chi tiêu thực tế từ các giao dịch thanh toán hợp lệ tính đến trước mốc Cutoff.
* **Công thức:** `monetary_amt = SUM(amount)` trên *Paid Transaction Scope*.
* **Quy tắc Default:** Nếu không có giao dịch thanh toán hợp lệ -> `monetary_amt = "0"`.
* **Kiểu dữ liệu:** `String` biểu diễn Decimal (ví dụ: `"120.00"`).

---

### 2.2. Tầng 2 — RFM Scores (Thang điểm 1 – 5)

Điểm số RFM quy đổi từ giá trị thô sang thang điểm từ **1 đến 5** (với 5 là tốt nhất, 1 là kém nhất).

#### A. Quy tắc chấm điểm Recency Score (`r_score`)
*Chú ý: Recency càng nhỏ (mới đặt gần đây) thì điểm R càng cao.*

| Khoảng `recency_days` | Điểm `r_score` | Ý nghĩa |
|---|:---:|---|
| <= 30 ngày | **5** | Rất mới (Active gần đây) |
| 31 - 90 ngày | **4** | Mới trung bình |
| 91 - 180 ngày | **3** | Có nguy cơ rời bỏ (At Risk) |
| 181 - 365 ngày | **2** | Đã lâu không quay lại |
| > 365 ngày hoặc `null` (chưa đặt) | **1** | Trầm lắng / Chưa phát sinh |

#### B. Quy tắc chấm điểm Frequency Score (`f_score`)
*Chú ý: Tần suất đặt phòng càng nhiều thì điểm F càng cao.*

| Số lượng `frequency_cnt` | Điểm `f_score` | Ý nghĩa |
|---|:---:|---|
| >= 6 booking | **5** | Đặt phòng cực kỳ thường xuyên |
| 4 - 5 booking | **4** | Đặt phòng thường xuyên |
| 2 - 3 booking | **3** | Đặt phòng thỉnh thoảng |
| 1 booking | **2** | Mới đặt 1 lần |
| 0 booking | **1** | Chưa từng đặt |

#### C. Quy tắc chấm điểm Monetary Score (`m_score`)
*Chú ý: Doanh thu chi tiêu càng lớn thì điểm M càng cao.*

| Tổng tiền `monetary_amt` (USD) | Điểm `m_score` | Ý nghĩa |
|---|:---:|---|
| > 500.00 | **5** | Chi tiêu rất cao (VIP) |
| 200.01 - 500.00 | **4** | Chi tiêu cao |
| 50.01 - 200.00 | **3** | Chi tiêu trung bình |
| 0.01 - 50.00 | **2** | Chi tiêu thấp |
| = 0.00 hoặc `"0"` | **1** | Chưa phát sinh doanh thu |

#### D. Mã tổng hợp RFM (`rfm_code`) và Điểm tổng (`rfm_sum`)
* **`rfm_code`:** Chuỗi ghép dạng `"R{r_score}F{f_score}M{m_score}"` (ví dụ: `"R5F5M5"` = Champion, `"R1F1M1"` = Dormant, `"R4F2M2"` = Active).
* **`rfm_sum`:** Tổng số điểm `r_score + f_score + m_score` (giá trị từ 3 đến 15).

---

## 3. BẢNG MỞ RỘNG FEATURE SCHEMA (RFM EXTENSION)

Các cột mở rộng này được ghép nối thêm vào `customer_feature_dataset`, bổ sung ngoài 11 cột bắt buộc của Sprint 1:

| Tên Cột (Field Name) | Kiểu Dữ Liệu | Giá Trị Mặc Định / Null | Nguồn Dữ Liệu / Tính Toán |
|---|---|---|---|
| `recency_days` | `Integer` | `null` | `days_since_last_booking` |
| `frequency_cnt` | `Integer` | `0` | `booking_count` |
| `monetary_amt` | `String` (Decimal) | `"0"` | `total_revenue` |
| `r_score` | `Integer` (1..5) | `1` | Quy đổi từ `recency_days` |
| `f_score` | `Integer` (1..5) | `1` | Quy đổi từ `frequency_cnt` |
| `m_score` | `Integer` (1..5) | `1` | Quy đổi từ `monetary_amt` |
| `rfm_code` | `String` (6 chars) | `"R1F1M1"` | `f"R{r_score}F{f_score}M{m_score}"` |
| `rfm_sum` | `Integer` (3..15) | `3` | `r_score + f_score + m_score` |

---

## 4. CÁC BƯỚC THỰC HIỆN (ACTION PLAN)

Toàn bộ code thực thi nằm trong `docs/sprint1/minh/verification/`, không đụng vào `src/` codebase sản xuất:

```text
  [Bước 1] Dùng lại fixture 17 case từ S1-ANL-03
     │
     ▼
  [Bước 2] Viết script rfm_calculator.py tính RFM từ output pipeline Sprint 1
     │
     ▼
  [Bước 3] Chạy và xuất bảng phân bố RFM (rfm_distribution_summary.md)
     │
     ▼
  [Bước 4] Gửi cho Lead làm căn cứ chốt Business Rule cho Customer Score (Option 2 / Sprint 2)
```

### Chi tiết từng bước:

#### 📌 Bước 1: Dùng lại fixture 17 case từ `S1-ANL-03`
* Không cần tạo thêm dữ liệu mới. Sử dụng trực tiếp 17 folder fixture trong `verification/case-01` -> `case-17` đã có, đủ đại diện các nhóm khách hàng (không booking, 1 booking, nhiều booking, VIP).

#### 📌 Bước 2: Viết script `rfm_calculator.py`
* **Vị trí:** `docs/sprint1/minh/verification/rfm_calculator.py`.
* **Nhiệm vụ:**
  1. Chạy pipeline Sprint 1 lấy `customer_feature_dataset.json` (dùng lại harness `httpx.MockTransport` từ `build_and_run.py`).
  2. Đọc 3 cột đầu vào: `days_since_last_booking`, `booking_count`, `total_revenue`.
  3. Áp dụng bảng quy tắc quy đổi Tầng 1 -> Tầng 2 ở §2, gắn thêm 8 cột RFM mới.
  4. Xuất file `rfm_feature_dataset_sample.json` vào thư mục `verification/` (không đụng `output/` sản xuất của repo).

#### 📌 Bước 3: Xuất bảng phân bố RFM
* Thống kê số khách rơi vào từng `r_score`, `f_score`, `m_score`, `rfm_code`.
* Ghi kết quả vào `docs/sprint1/minh/rfm_distribution_summary.md` để Lead đọc và chốt ngưỡng.

#### 📌 Bước 4: Gửi cho Lead (Vương)
* Gửi file `rfm_distribution_summary.md` để Vương làm căn cứ thực tế chốt Business Rule phân hạng Customer Score (Gold / Silver / Bronze) trước khi Sprint 2 bắt đầu.

---

## 5. VÍ DỤ MINH HỌA TÍNH TOÁN (WORKED EXAMPLES)

### Ví dụ 1: Customer A (Khách VIP tích cực)
* **Dữ liệu thô:** `last_booking_date = 2026-07-20` (`as_of_date = 2026-07-23`), `booking_count = 5`, `total_revenue = "350.00"`.
* **Tính toán:**
  - `recency_days` = 2026-07-23 - 2026-07-20 = 3 ngày -> <= 30 ngày -> **`r_score = 5`**.
  - `frequency_cnt` = 5 booking -> thuộc khoảng 4 - 5 -> **`f_score = 4`**.
  - `monetary_amt` = 350.00 USD -> thuộc khoảng 200.01 - 500.00 -> **`m_score = 4`**.
* **Kết quả RFM:** `rfm_code = "R5F4M4"`, `rfm_sum = 13`.

### Ví dụ 2: Customer B (Khách mới chưa có Booking)
* **Dữ liệu thô:** Không có booking, `booking_count = 0`, `total_revenue = "0"`.
* **Tính toán:**
  - `recency_days` = `null` -> **`r_score = 1`**.
  - `frequency_cnt` = 0 -> **`f_score = 1`**.
  - `monetary_amt` = `"0"` -> **`m_score = 1`**.
* **Kết quả RFM:** `rfm_code = "R1F1M1"`, `rfm_sum = 3`.

---

## 6. ĐẦU RA CUỐI CÙNG

| File | Mục đích |
|---|---|
| [`rfm_feature_specification.md`](rfm_feature_specification.md) (file này) | Công thức + Schema RFM mở rộng để Lead và Sprint 2 tham chiếu |
| [`rfm_distribution_summary.md`](rfm_distribution_summary.md) | Bảng phân bố điểm RFM — input cho Lead chốt Business Rule Customer Score |
| [`verification/rfm_calculator.py`](verification/rfm_calculator.py) | Script tính toán RFM chạy trên 17 case verification |
| [`verification/test_rfm_calculator.py`](verification/test_rfm_calculator.py) | Unit tests cho các hàm tính điểm `calc_r_score`, `calc_f_score`, `calc_m_score` (5 passed) |
| [`verification/rfm_feature_dataset_sample.json`](verification/rfm_feature_dataset_sample.json) | Output mẫu 20 dòng customer chứa đủ 11 cột gốc + 8 cột RFM mở rộng |
