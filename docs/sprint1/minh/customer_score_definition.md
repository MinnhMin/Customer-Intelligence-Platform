# Định nghĩa Customer Score Thử nghiệm (Bonus `S1-ANL-05` — Gối đầu Sprint 2)

| Field | Value |
|---|---|
| **Task** | `S1-ANL-05` — Customer Score thử nghiệm (Gold / Silver / Bronze) |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Mục đích** | Bonus Sprint 1 — Đặt sẵn tầng phân hạng lên trên RFM để Sprint 2 Epic 2 (Customer Score) có điểm khởi đầu và có căn cứ số liệu để chốt Business Rule |
| **Phụ thuộc** | [`S1-ANL-04`](rfm_feature_specification.md) (đã xong), Sprint 1 DoD |
| **Tài liệu căn cứ** | [`rfm_feature_specification.md`](rfm_feature_specification.md), [`rfm_distribution_summary.md`](rfm_distribution_summary.md), [`business_definition.md`](business_definition.md), [`total_revenue.md`](total_revenue.md) |

> ### ⚠️ Phạm vi
> Tài liệu này **nằm ngoài phạm vi bắt buộc của Sprint 1** và **không phải model production**.
> Toàn bộ ngưỡng bên dưới là **đề xuất chưa được Lead phê duyệt**, hiệu chỉnh trên 20 customer fixture nhân tạo.
> Mục đích duy nhất: làm bối cảnh cho Customer Segmentation và Customer Score ở Sprint 2.

---

## 1. MỤC TIÊU VÀ NGUYÊN TẮC THIẾT KẾ

### 1.1. Mục tiêu
- Ánh xạ `rfm_sum` (đã tính ở `S1-ANL-04`) sang một hạng khách hàng duy nhất, dễ đọc với Marketing và CRM.
- Mỗi hạng phải **giải thích được**: nhìn vào một khách bất kỳ là truy ra được vì sao khách đó ở hạng đó.
- Cung cấp cho Lead **bảng phân bố và phân tích độ nhạy** để chốt ngưỡng chính thức ở Sprint 2, thay vì chốt theo cảm tính.

### 1.2. Nguyên tắc thiết kế
1. **Chỉ thêm cột, không sửa cột:** 2 cột mới nằm ngoài 11 cột Contract Sprint 1 và 8 cột RFM của `S1-ANL-04`.
2. **Ngưỡng tách rời khỏi logic:** Toàn bộ ngưỡng nằm trong bảng cấu hình `TIER_THRESHOLDS`. Lead đổi số thì chỉ sửa một bảng, không đụng công thức.
3. **Không tự quy đổi tiền tệ:** Kế thừa nguyên vẹn Quyết định #3 của Sprint 1 (chỉ `USD`). Xem cảnh báo ở [§7](#7-ghi-chú-riêng--vấn-đề-tiền-tệ-vnd-cần-hỏi-lead-và-team-a).
4. **Fail loud:** `rfm_sum` ngoài dải `3..15` sẽ báo lỗi thay vì đoán hạng — đó là dấu hiệu tầng RFM hỏng.

---

## 2. VỊ TRÍ TRONG KIẾN TRÚC FEATURE

```text
  [Sprint 1 — S1-ANL-02]      [S1-ANL-04]            [S1-ANL-05 — tài liệu này]
  11 cột bắt buộc        ->   + 8 cột RFM       ->   + 2 cột phân hạng
                              (Extended)             (Extended)

  booking_count               recency_days           customer_tier
  total_revenue               frequency_cnt          score_explanation
  days_since_last_booking     monetary_amt
  ...                         r_score / f_score
                              m_score / rfm_code
                              rfm_sum          ──────┘  (đầu vào duy nhất)
```

Tầng 3 chỉ đọc đúng **một** trường: `rfm_sum`. Không đọc lại dữ liệu thô, không tính lại metric nào.

### Bảng mở rộng schema

| Tên Cột | Kiểu Dữ Liệu | Giá Trị Mặc Định | Nguồn Dữ Liệu / Tính Toán |
|---|---|---|---|
| `customer_tier` | `String` | `"Bronze"` | Tra `rfm_sum` trong `TIER_THRESHOLDS` |
| `score_explanation` | `String` | — | Câu giải thích sinh tự động từ `rfm_sum` và dải hạng |

---

## 3. BẢNG NGƯỠNG PHÂN HẠNG (ĐỀ XUẤT)

Bảng cấu hình, hiện thực tại `verification/customer_score_calculator.py` → `TIER_THRESHOLDS`:

| Hạng | `rfm_sum` | Diễn giải nghiệp vụ |
|---|:---:|---|
| **Gold** | 10 – 15 | Khách giá trị cao — cần giữ chân, ưu tiên chăm sóc |
| **Silver** | 7 – 9 | Khách trung bình — có tiềm năng nâng hạng |
| **Bronze** | 3 – 6 | Khách mới hoặc không hoạt động — cần kích hoạt lại |

### Vì sao là 10 và 7?

Dải `rfm_sum` chạy từ 3 đến 15 (13 giá trị). Chia đều ba phần sẽ ra `3–6 / 7–11 / 12–15`. Ngưỡng đề xuất giữ nguyên biên Bronze ở 6, nhưng **hạ biên Gold từ 12 xuống 10**, vì:

- Điểm Monetary (`m_score`) trên bộ fixture chỉ đạt tối đa 3 ([§6.5](#65-điểm-monetary-chưa-hiệu-chỉnh-được-chặn)), nên `rfm_sum` không thể vượt 13 về lý thuyết và thực đo chỉ tới 11.
- Giữ ngưỡng Gold ở 12 thì **không khách nào vào Gold** — xem bảng độ nhạy ở §4.

Đây là điều chỉnh **thích ứng với khuyết tật của dữ liệu mẫu**, không phải một ngưỡng nghiệp vụ đã được chứng minh. Lead cần chốt lại trên dữ liệu thật.

---

## 4. PHÂN BỐ TRÊN 20 CUSTOMER FIXTURE

**Nguồn:** 17 fixture kiểm thử của `S1-ANL-03` (20 dòng customer) — **KHÔNG phải dữ liệu thật**.

**Tái lập:**

```powershell
$env:PYTHONPATH = "src"
$env:PYTHONIOENCODING = "utf-8"
python docs/sprint1/minh/verification/customer_score_calculator.py
Remove-Item Env:PYTHONPATH, Env:PYTHONIOENCODING
```

### 4.1. Phân bố theo ngưỡng đề xuất

| Hạng | `rfm_sum` | Số customer | Tỷ lệ |
|---|:---:|:---:|:---:|
| Gold | 10 – 15 | 4 | 20% |
| Silver | 7 – 9 | 14 | 70% |
| Bronze | 3 – 6 | 2 | 10% |

### 4.2. Độ nhạy theo ngưỡng Gold (giữ Bronze `<= 6`)

| Ngưỡng Gold | Gold | Silver | Bronze |
|:---:|:---:|:---:|:---:|
| `>= 9` | 7 (35%) | 11 (55%) | 2 (10%) |
| **`>= 10`** (đề xuất) | **4 (20%)** | **14 (70%)** | **2 (10%)** |
| `>= 11` | 3 (15%) | 15 (75%) | 2 (10%) |
| `>= 12` | 0 (0%) | 18 (90%) | 2 (10%) |

Bảng này là thứ Lead cần nhất: nó cho thấy **ngưỡng Gold chỉ có 3 lựa chọn thực tế** (9, 10, 11), và ngưỡng 12 trở lên làm hạng Gold rỗng hoàn toàn.

### 4.3. Doanh thu theo hạng — kiểm tra tính hợp lý

| Hạng | `total_revenue` thấp nhất | cao nhất |
|---|---:|---:|
| Gold | 5.00 | 120.00 |
| Silver | 0.00 | 50.00 |
| Bronze | 0.00 | **120.00** |

**Bảng này cho thấy một vấn đề nghiêm trọng:** `120.00 USD` — mức chi tiêu cao nhất trong toàn bộ dataset — xuất hiện ở **cả Gold lẫn Bronze**. Và một khách chỉ chi `5.00 USD` vẫn xếp Gold. Xem [§6.4](#64-gold-không-phản-ánh-chi-tiêu).

---

## 5. VÍ DỤ MINH HỌA (WORKED EXAMPLES)

Cả 4 ví dụ dưới đây là **dòng có thật** trong `verification/customer_score_dataset_sample.json`.

### Ví dụ 1 — Gold "đúng nghĩa"
* **Dữ liệu thô:** 3 booking, `total_revenue = "120.00"`, đặt cách đây 3 ngày.
* **RFM:** `R5F3M3` → `rfm_sum = 5 + 3 + 3 = 11`.
* **Kết quả:** `customer_tier = "Gold"` (11 ∈ [10..15]).
* **Nhận xét:** Cả ba điểm `r_score`, `f_score`, `m_score` đều khá — đây là hồ sơ Gold hợp lý.

### Ví dụ 2 — Gold nhờ tần suất, không nhờ tiền ⚠️
* **Dữ liệu thô:** 8 booking, `total_revenue = "5.00"`, đặt cách đây 43 ngày.
* **RFM:** `R4F5M2` → `rfm_sum = 4 + 5 + 2 = 11`.
* **Kết quả:** `customer_tier = "Gold"` — **ngang hạng với Ví dụ 1 dù chi ít hơn 24 lần**.
* **Nhận xét:** `rfm_sum` cộng ngang ba điểm thành phần, nên `f_score` cao bù trọn vẹn cho `m_score` thấp. Cần Lead quyết định ([§6.4](#64-gold-không-phản-ánh-chi-tiêu)).

### Ví dụ 3 — Silver điển hình
* **Dữ liệu thô:** 2 booking, `total_revenue = "50.00"`, đặt cách đây 43 ngày.
* **RFM:** `R4F3M2` → `rfm_sum = 9`.
* **Kết quả:** `customer_tier = "Silver"` (9 ∈ [7..9]) — sát biên trên, chỉ cần thêm 1 điểm bất kỳ là lên Gold.

### Ví dụ 4 — Bronze dù chi cao nhất dataset ⚠️
* **Dữ liệu thô:** 0 booking hợp lệ, `total_revenue = "120.00"`, `days_since_last_booking = null`.
* **RFM:** `R1F1M3` → `rfm_sum = 1 + 1 + 3 = 5`.
* **Kết quả:** `customer_tier = "Bronze"`.
* **Nhận xét:** Đây là hệ quả trực tiếp của **Quyết định D3 / Hướng B** (booking tương lai đã thanh toán không nằm trong Booking Count Scope). Khách đã trả tiền thật nhưng bị xếp hạng thấp nhất. Cần Lead quyết định ([§6.6](#66-xung-đột-với-quyết-định-d3)).

---

## 6. BUSINESS RULE CẦN LEAD QUYẾT ĐỊNH

> **Gửi Lead (Vương):** Đây là các điểm mà Analytics **không tự quyết được** vì chúng là lựa chọn nghiệp vụ, không phải lựa chọn kỹ thuật. Mỗi mục nêu rõ hiện trạng và phương án.

### 6.1. Chốt con số ngưỡng Gold
Hiện đề xuất `>= 10`. Bảng §4.2 cho thấy chỉ có 3 lựa chọn khả thi trên dữ liệu mẫu: 9 (Gold 35%), 10 (20%), 11 (15%). **Cần Lead chọn một, hoặc hoãn tới khi có dữ liệu thật.**

### 6.2. Phân bố 70% Silver có chấp nhận được không?
Với ngưỡng đề xuất, 14/20 khách rơi vào Silver. Một hạng chiếm 70% dân số thì **gần như không có giá trị phân loại** cho chiến dịch marketing. Phương án: tách Silver thành hai bậc, hoặc chấp nhận và xử lý ở tầng segmentation Sprint 2.

### 6.3. Ba điểm thành phần có nên ngang trọng số không?
`rfm_sum = r + f + m` mặc định coi Recency, Frequency, Monetary quan trọng như nhau. Với mô hình kinh doanh khách sạn, **Monetary thường được đánh trọng số cao hơn**. Nếu Lead muốn đổi, công thức sẽ thành `w_r*r + w_f*f + w_m*m` và toàn bộ dải điểm cùng ngưỡng phải tính lại.

### 6.4. Gold không phản ánh chi tiêu
Bằng chứng ở §4.3 và Ví dụ 2: khách chi `5.00 USD` và khách chi `120.00 USD` **cùng hạng Gold**. Phương án nếu Lead thấy không chấp nhận được:
- Thêm **điều kiện sàn** cho Gold, ví dụ `rfm_sum >= 10 AND m_score >= 3`; hoặc
- Đánh trọng số Monetary (§6.3).

### 6.5. Điểm Monetary chưa hiệu chỉnh được (chặn)
Trên bộ fixture, `m_score` **chỉ nhận giá trị 1–3**; hai bậc 4 (`> 200 USD`) và 5 (`> 500 USD`) có **0 khách**. Doanh thu cao nhất toàn dataset là `120.00 USD`.

Nguyên nhân: 17 fixture được dựng cho `S1-ANL-03` để kiểm thử **biên nghiệp vụ** (booking hủy, sai currency, quá cutoff), dùng số tròn nhỏ cho dễ tính tay. Chúng chưa bao giờ được thiết kế để mô phỏng phân bố chi tiêu thực tế.

**Hệ quả:** mọi ngưỡng liên quan tới tiền trong tài liệu này đều **chưa có căn cứ**. Cần chạy lại trên dữ liệu thật của Team A trước khi chốt.

### 6.6. Xung đột với Quyết định D3
Ví dụ 4: khách đã thanh toán `120.00 USD` cho booking tương lai bị xếp **Bronze** — cùng hạng với khách chưa phát sinh gì (`R1F1M1`, `rfm_sum = 3`). Đây là hành vi **đúng theo Quyết định D3 đã chốt**, nhưng khi đưa vào Customer Score thì kết quả có thể phản trực giác với Marketing. Lead cần xác nhận đây là ý đồ mong muốn, hay Customer Score cần một quy tắc riêng cho nhóm này.

### 6.7. Khách chưa phát sinh gì có nên được xếp hạng không?
`R1F1M1` (`rfm_sum = 3`) hiện nhận `Bronze`. Phương án khác: trả `null` hoặc `"Unranked"` để phân biệt **"khách kém"** với **"chưa đủ dữ liệu để đánh giá"**. Hai nhóm này cần chiến dịch hoàn toàn khác nhau.

---

## 7. GHI CHÚ RIÊNG — VẤN ĐỀ TIỀN TỆ (VND): CẦN HỎI LEAD VÀ TEAM A

> Mục này tách riêng vì **không thể giải quyết trong nội bộ Analytics**. Nó cần câu trả lời từ **Team A** (dữ liệu thật ra sao) trước, rồi mới tới quyết định của **Lead** (xử lý thế nào).

### 7.1. Hiện trạng

**Quyết định #3** (`business_definition.md:89`, chi tiết tại `total_revenue.md:54`):

> Sprint 1 chỉ nhận `USD`; **không quy đổi sang VND và không dùng exchange rate**. Transaction khác `USD` không cộng vào revenue và phải được ghi nhận Data Quality Issue.

Quyết định này đã được kiểm thử đầy đủ: 6 case trong `metric_verification_log.md`, cộng `tests/unit/test_transaction_checks.py`. Trong `case-06` có một transaction `1.000.000 VND` được tiêm vào để chứng minh nó **bị loại hoàn toàn**, không quy đổi phần nào.

**Dữ liệu hiện có:**

| Nguồn | USD | VND |
|---|:---:|:---:|
| Mock-data Team A (`team-b-api-contract/mock-data/`) | 7 | 0 |
| Fixture kiểm thử `S1-ANL-03` | 76 | 1 *(tiêm vào để test loại bỏ)* |

Nghĩa là **toàn bộ số liệu trong tài liệu này được tính trong một thế giới thuần USD**.

### 7.2. Vì sao đây là rủi ro với Customer Score

Sản phẩm là nền tảng đặt phòng tại Việt Nam. Nếu dữ liệu production của Team A có tỷ trọng giao dịch VND đáng kể thì với Quyết định #3:

- Doanh thu VND **bị loại khỏi `total_revenue`** — không phải tính sai, mà bỏ hẳn theo đúng thiết kế.
- Khách chi nhiều bằng VND sẽ nhận `m_score = 1`, **y như khách chưa tiêu đồng nào**.
- Sai lệch này **có hệ thống**, không ngẫu nhiên: nó dồn toàn bộ nhóm khách thanh toán nội tệ xuống đáy thang điểm Monetary.
- Mọi ngưỡng Gold/Silver/Bronze hiệu chỉnh trong tình trạng đó đều vô nghĩa.

Nói cách khác: **chưa biết có quy đổi VND hay không thì chưa thể chốt các ngưỡng của `m_score`.** Hai việc này phụ thuộc nhau.

### 7.3. Câu hỏi cần Team A trả lời

1. Dữ liệu production thực tế có bao nhiêu phần trăm transaction ở `VND` (và các currency khác ngoài `USD`)?
2. `amount` của transaction VND lưu ở đơn vị nào — đồng, hay nghìn đồng?
3. Có sẵn trường tỷ giá tại thời điểm giao dịch không, hay hệ thống chỉ lưu số tiền và mã tiền tệ?
4. Một booking có thể có nhiều transaction khác currency không?

### 7.4. Câu hỏi cần Lead quyết định (sau khi có câu trả lời từ Team A)

1. Sprint 2 có gỡ giới hạn "chỉ USD" không, hay tiếp tục giữ?
2. Nếu quy đổi: dùng **tỷ giá tại thời điểm giao dịch** hay **tỷ giá tại `as_of_date`**? Hai cách cho kết quả khác nhau và ảnh hưởng tới khả năng tái lập của dataset.
3. Nguồn tỷ giá là gì, ai sở hữu, cập nhật theo tần suất nào?
4. Đơn vị báo cáo cuối cùng của `total_revenue` là `USD` hay `VND`?

### 7.5. Khoảng trống trong Backlog

Đã rà toàn bộ `BACKLOG/`: **chưa có task nào** cho việc quy đổi tiền tệ hay chốt nguồn tỷ giá ở Sprint 2 hoặc Sprint 3. Quyết định #3 ghi rõ phạm vi là "Sprint 1", nhưng chưa ai nhận việc gỡ giới hạn đó.

**Đề xuất:** mở một task Sprint 2 cho hạng mục này, và coi nó là **điều kiện tiên quyết** của `S2-DATA-03` (Customer Score Dataset) — vì scoring pipeline không thể cho ra `Monetary` đáng tin nếu chuyện tiền tệ chưa ngã ngũ.

---

## 8. ĐẦU RA CUỐI CÙNG

| File | Mục đích |
|---|---|
| [`customer_score_definition.md`](customer_score_definition.md) (file này) | Định nghĩa Customer Score, bảng ngưỡng, business rule cần Lead chốt |
| [`verification/customer_score_calculator.py`](verification/customer_score_calculator.py) | Script phân hạng + phân tích độ nhạy, chạy trên 17 case |
| [`verification/test_customer_score_calculator.py`](verification/test_customer_score_calculator.py) | Unit tests cho bảng ngưỡng, biên hạng và worked examples (8 passed) |
| [`verification/customer_score_dataset_sample.json`](verification/customer_score_dataset_sample.json) | Output mẫu 20 dòng: 11 cột Sprint 1 + 8 cột RFM + 2 cột phân hạng |
