# Nhật ký kiểm tra metric

| Field | Value |
|---|---|
| **Task** | `S1-ANL-03` — Kiểm tra metric bằng customer đại diện |
| **Owner** | Nguyễn Tuấn Minh |
| **Reviewer** | Cao Đặng Quốc Vương (nghiệp vụ) · Nguyễn Khánh Toàn (tái lập) |
| **Trạng thái** | **CHỜ REVIEW 29/07** — 16/16 case đã chạy; 3 chênh lệch: D2 đã sửa, D1 và D3 cần xử |

Bộ tài liệu gồm 3 file:

| File | Nội dung |
|---|---|
| **`metric_verification_log.md`** (file này) | Công thức · kết quả đối chiếu · chênh lệch · tóm tắt gửi review |
| [`metric_verification_cases.md`](metric_verification_cases.md) | 16 case chi tiết: input, lọc phạm vi, phép thế vào công thức |
| [`metric_verification_survey.md`](metric_verification_survey.md) | Khảo sát phân bố dữ liệu (bước 6) và chênh lệch D3 |

Dữ liệu đầu vào dạng JSON nằm ở `verification/case-NN/`.

Giá trị **kỳ vọng** tính tay chỉ từ tài liệu và chốt vào git **trước khi** chạy pipeline (commit `47cc9d5`). Giá trị **thực tế** lấy từ output pipeline, không sửa lại kỳ vọng cho khớp.

**Tái lập:**

```
PYTHONPATH=src python docs/sprint1/minh/verification/build_and_run.py       # 16 case
PYTHONPATH=src python docs/sprint1/minh/verification/distribution_survey.py # khảo sát
```

Cả hai chạy vào thư mục tạm, không đụng `output/` của repo.

---

# Phần 1 — Công thức

## 1.1 Ba phạm vi lọc

Mọi feature đều đọc từ một trong ba phạm vi. Lọc phạm vi **một lần**, rồi mọi feature dùng lại kết quả đó.

**Booking Count Scope** — dùng cho `booking_count`, `first_booking_date`, `last_booking_date`:

```
Booking Count Scope = các Booking thỏa CẢ HAI:
    status ∈ {confirmed, completed}
    booking_date ≤ as_of_date
```

**Completed Booking Scope** — dùng cho `favorite_hotel_id`:

```
Completed Booking Scope = các Booking thỏa CẢ HAI:
    status = completed
    booking_date ≤ as_of_date
```

**Paid Transaction Scope** — dùng cho `total_revenue`, `avg_spending`:

```
Paid Transaction Scope = các Transaction thỏa TẤT CẢ:
    status = paid
    currency = USD
    created_at < cutoff
    booking_id trỏ tới Booking tồn tại, không cancelled, không bị cách ly

    cutoff = 00:00:00 UTC+07:00 của ngày kế tiếp as_of_date

Chỉ xét Transaction đã qua validation:
    amount parse được thành Decimal và ≥ 0   (amount = 0 hợp lệ)
    created_at có timezone offset
```

> **Quan hệ:** Completed Booking Scope luôn là **tập con** của Booking Count Scope. Booking `confirmed` nằm trong Booking Count Scope nhưng **không** nằm trong Completed Booking Scope.

## 1.2 Tám công thức

```
booking_count           = COUNT(DISTINCT booking.id)  trên Booking Count Scope
                          không có → 0

first_booking_date      = MIN(booking_date)           trên Booking Count Scope
                          không có → null

last_booking_date       = MAX(booking_date)           trên Booking Count Scope
                          không có → null

days_since_last_booking = as_of_date − last_booking_date
                          không có last → null

total_revenue           = SUM(amount)                 trên Paid Transaction Scope
                          không có → "0"

avg_spending            = total_revenue ÷ COUNT(DISTINCT booking_id)
                                                      trên Paid Transaction Scope
                          rồi ROUND(2 chữ số, ROUND_HALF_UP)
                          mẫu số = 0 → null

favorite_hotel_id       = hotel_id có COUNT(DISTINCT booking.id) lớn nhất
                                                      trên Completed Booking Scope
                          hòa → MIN(hotel_id)
                          không có → null

favorite_location       = trim(Hotel.city của favorite_hotel_id)
                          rỗng sau trim / hotel không ánh xạ / favorite null → null
```

## 1.3 Quy tắc đếm Data Quality event

Dòng bị loại khỏi phạm vi thì hỏi: **lỗi dữ liệu** hay **ngoài snapshot**?

| Lý do bị loại | DQ event? | Quyết định |
|---|:---:|---|
| Booking `pending` / `cancelled` | Không | #1 — trạng thái bình thường |
| Booking `confirmed` (với favorite hotel) | Không | #5 — ngoài phạm vi |
| Transaction `pending` / `failed` / `refunded` | Không | #2 |
| Transaction `created_at ≥ cutoff` | **Không** | #8 — ngoài snapshot |
| Transaction `currency ≠ USD` | **Có** | #3 |
| Transaction `amount` âm / không parse được | **Có** | #11 |
| Transaction `created_at` thiếu timezone offset | **Có** | #8 |
| Transaction orphan / Booking cha `cancelled` | **Có** | #7 |
| Trùng `transaction.id` — dedupe hoặc cách ly | **Có** | #10 |
| Trùng `booking.id` — dedupe hoặc cách ly | **Có** | #13 |
| `Hotel.city` rỗng sau trim | **Có** | #12 |
| `favorite_hotel_id` không ánh xạ được Hotel | **Có** | #12 |

Hai dòng ngược nhau là chỗ dễ sai nhất: cùng là vấn đề thời gian, `created_at` sau cutoff **không** phải lỗi, còn thiếu timezone offset **là** lỗi.

Event đếm **theo ID bị ảnh hưởng**, không phải theo bản ghi. Số bản ghi bị loại đếm riêng ở `quarantined_*_count`.

## 1.4 Quy ước bộ dữ liệu

- `as_of_date = 2026-07-23` cho mọi case → **cutoff = `2026-07-24T00:00:00+07:00` = `2026-07-23T17:00:00Z`**
- Hotel dùng lại: `10` = `"Da Nang"` · `5` = `"Ha Noi"`
- Transaction không ghi `created_at` thì mặc định `2026-05-02T10:00:00+07:00` (hợp lệ, trước cutoff)
- Mọi dòng có `as_of_date = 2026-07-23`, `data_version = "sprint1"` — không lặp lại trong từng bảng

Ba khoảng ngày dùng lại:

| `last_booking_date` | Phép trừ | `days_since_last_booking` |
|---|---|---|
| `2026-05-01` | `07-23 − 05-01` | `83` |
| `2026-06-10` | `07-23 − 06-10` | `43` |
| `2026-07-20` | `07-23 − 07-20` | `3` |

---

# Phần 2 — Kết quả đối chiếu

Chạy 29/07/2026 trên commit `d68f2a8`, nhánh `feature/sprint1-metric-verification`.

Bảng ghi **giá trị kỳ vọng**. Thực tế trùng kỳ vọng ở mọi ô, **trừ những ô in đậm** có ghi giá trị thực tế kèm theo. Chi tiết cách tính từng case xem [`metric_verification_cases.md`](metric_verification_cases.md).

| # | `booking_count` | `total_revenue` | `avg_spending` | `first` | `last` | `days` | `fav_hotel` | `fav_location` | DQ |
|---:|---:|---|---|---|---|---:|---:|---|---:|
| 1 | 0 | `"0"` | `null` | `null` | `null` | `null` | `null` | `null` | 0 |
| 2 | 1 | `"50.00"` | `"50.00"` | 05-01 | 05-01 | 83 | 10 | `"Da Nang"` | 0 |
| 3 | 3 | `"120.00"` | `"40.00"` | 05-01 | 07-20 | 3 | 10 | `"Da Nang"` | 0 |
| 4 | 1 | `"50.00"` | `"50.00"` | 05-01 | 05-01 | 83 | 10 | `"Da Nang"` | 1 |
| 5 | 2 | `"0"` | `null` | 05-01 | 06-10 | 43 | 5 | `"Ha Noi"` | 0 |
| 6 | 1 | `"50.00"` | `"50.00"` | 05-01 | 05-01 | 83 | 10 | `"Da Nang"` | 1 |
| 7 | 2 | `"80.00"` | `"40.00"` | 05-01 | 06-10 | 43 | 10 | `"Da Nang"` | 1 |
| 8 | 2 | `"50.00"` | `"50.00"` | 05-01 | 06-10 | 43 | 10 | `"Da Nang"` | 1 |
| 9 | 2 | `"0.00"` | `"0.00"` | 05-01 | 06-10 | 43 | 10 | `"Da Nang"` | 1 |
| 10 | 1 | `"50.00"` | `"50.00"` | 05-01 | 05-01 | 83 | 10 | `"Da Nang"` | 1 |
| 11 | 2 | `"50.00"` | `"50.00"` | 05-01 | 06-10 | 43 | 10 | `"Da Nang"` | 0 |
| 12 | 1 | `"50.00"` | `"50.00"` | 05-01 | 05-01 | 83 | 10 | `"Da Nang"` | 1 |
| 13 · KH1 | 1 | `"0"` | `null` | 05-01 | 05-01 | 83 | 10 | `null` | — |
| 13 · KH2 | 1 | `"0"` | `null` | 05-01 | 05-01 | 83 | 7 | `null` | — |
| 13 · KH3 | 1 | `"0"` | `null` | 05-01 | 05-01 | 83 | 5 | `"Ha Noi"` | **2 → thực tế 3** |
| 14 | 2 | `"50.00"` | `"50.00"` | 05-01 | 06-10 | 43 | 10 | `"Da Nang"` | 1 |
| 15 | 1 | `"30.00"` | `"30.00"` | 06-10 | 06-10 | 43 | 10 | `"Da Nang"` | 2 |
| 16 · KH1 | 3 | `"100.00"` | **`"33.33"` → `"33.33333333333333333333333333"`** | 05-01 | 07-20 | 3 | 10 | `"Da Nang"` | 0 |
| 16 · KH2 | 8 | `"5.00"` | **`"0.63"` → `"0.625"`** | 06-10 | 06-10 | 43 | 10 | `"Da Nang"` | 0 |

**15/16 case khớp toàn bộ 8 feature.** Chỉ case 16 lệch giá trị; chỉ case 13 lệch số event.

Loại DQ event thực tế:

| # | `event_type` |
|---:|---|
| 4 | `cancelled_parent_booking` |
| 6 | `non_usd_currency` |
| 7 | `duplicate_transaction_same_contribution` |
| 8 | `duplicate_transaction_conflicting` |
| 9 | `invalid_amount` |
| 10 | `orphan_transaction_booking` |
| 12 | `invalid_timezone` |
| 13 | `empty_hotel_city` · `favorite_hotel_unmapped` · `orphan_booking_hotel` |
| 14 | `duplicate_booking_same_contribution` |
| 15 | `duplicate_booking_conflicting` · `orphan_transaction_booking` |

## 2.1 Bốn khẳng định khó nhất — đều đạt

**Case 11 · `DQ = 0`.** Transaction đúng `17:00:00Z` bị loại vì phép so sánh là `<` chứ không phải `≤`, nhưng **không** sinh event. Pipeline phân biệt đúng "ngoài snapshot" với "lỗi dữ liệu" — nếu sai, mỗi lần chạy sẽ báo động giả và Data Quality Report mất giá trị.

**Case 15 · cả 8 feature khớp.** Một dòng dữ liệu hỏng làm đổi toàn bộ: `first_booking_date` nhảy từ `2026-05-01` sang `2026-06-10` vì booking sớm nhất bị cách ly, `total_revenue` mất `50.00` vì Transaction con mất parent. Mệnh đề *"Booking bị cách ly không làm parent cho Transaction"* được thực thi đúng.

**Case 9 · `avg_spending = "0.00"` chứ không phải `null`.** `amount = 0` là giao dịch hợp lệ theo #11 nên booking vẫn vào mẫu số. Hai kết quả khác nghĩa: `"0.00"` là *đã chi 0 đồng*, `null` là *chưa từng chi*.

**Case 13 · `favorite_hotel_id = 7` giữ nguyên** dù hotel không ánh xạ được; chỉ `favorite_location` bị `null`.

---

# Phần 3 — Truy vết độ phủ

Mỗi quyết định nghiệp vụ phải có ít nhất một case chạm tới.

| Quyết định | Case phủ |
|---|---|
| #1 Status đếm `booking_count` | 3, 4 |
| #2 Nguồn revenue | 2 |
| #3 Chỉ USD, không quy đổi | 6 |
| #4 Mốc `booking_date` | 2, 3 |
| #5 Favorite Hotel | 3 (thắng bằng count), 5 (thắng bằng hòa) |
| #6 Loyalty | — hoãn Sprint 2, không sinh feature |
| #7 Transaction hợp lệ | 4 (parent cancelled), 10 (orphan) |
| #8 Mốc thời gian revenue | 11 (biên cutoff), 12 (thiếu offset) |
| #9 Mẫu số `avg_spending` | 2, 8, 9, 16 |
| #10 Trùng `transaction.id` | 7 (dedupe), 8 (cách ly) |
| #11 Validation `amount` | 9 |
| #12 Chuẩn hóa `favorite_location` | 13 (3 nhánh) |
| #13 Trùng `booking.id` | 14 (dedupe), 15 (cách ly + dây chuyền) |
| #14 Làm tròn `avg_spending` | 16 (có làm tròn không + chế độ nào) |

**14/14 quyết định được phủ.** #6 trống là hợp lệ vì Sprint 1 không sinh feature loyalty nào.

Quyết định #10 và #13 mỗi cái có **hai nhánh** chạy qua hai đường code khác nhau nên cần hai case; #8 sau thay đổi 29/07 cũng thành hai vế. Bản plan cũ gộp nên chỉ có 13 case.

**Cách tự soát:** quét ngược bảng này. Quyết định nào không có case phủ thì hoặc thiếu case, hoặc phải giải thích được vì sao nó không ảnh hưởng dataset.

---

# Phần 4 — Chênh lệch

| # | Nguồn | Đối tượng | Kỳ vọng | Thực tế | Loại | Xử lý | Trạng thái |
|---|---|---|---|---|---|---|---|
| **D1** | case 16 | `avg_spending` | `"33.33"` / `"0.63"` | `"33.333…"` / `"0.625"` | Implementation | Toàn thêm `quantize` | **MỞ** |
| **D2** | case 13 | Số DQ event | `2` | `3` | Tài liệu | Bổ sung Contract §4 | **ĐÃ SỬA** |
| **D3** | khảo sát | `booking_count` vs `total_revenue` | — | `bc = 0` mà `rev = "120.00"` | Tài liệu | Vương chốt A/B/C | **MỞ** |

Không có chênh lệch nào thuộc loại *chấp thuận có lý do*.

## 4.1 D1 — `avg_spending` không làm tròn

`metrics.py` chia `Decimal` thuần rồi trả thẳng, không `quantize`, không khai báo rounding mode. `export.py` dùng `str(Decimal)` nên toàn bộ chữ số lộ ra file bàn giao.

KH2 cho biết thêm điều KH1 không cho biết: kết quả là `0.625` **nguyên vẹn**, không phải `0.62`. Nghĩa là code **không làm tròn gì cả**, chứ không phải làm tròn sai chế độ — hai lỗi khác nhau, cần hai test khác nhau.

Sửa: `quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)` áp ở bước cuối sau phép chia, không đụng `total_revenue`.

Đây là **F3** đã dự đoán trước khi chạy. Nguyên nhân gốc không phải Toàn làm sai — quyết định #14 chốt 28/07 trên nhánh này và **chưa bao giờ vào `dev`**, nên cả Toàn lẫn Vương đều không biết nó tồn tại.

## 4.2 D2 — thiếu một event trong danh mục tài liệu · ĐÃ SỬA

Hotel `7` không tồn tại gây **hai** event ở hai tầng, cả hai đều đúng:

| Tầng | Event | Câu hỏi nó trả lời |
|---|---|---|
| Referential | `orphan_booking_hotel` | Booking có trỏ tới Hotel có thật không? |
| Feature | `favorite_hotel_unmapped` | `favorite_location` vì sao `null`? |

`feature_dataset_contract.md` §4 chỉ liệt kê event tầng feature. `customer_dictionary.md:92` của Vương thì **có** ghi — nên đây là lệch giữa hai tài liệu, không phải lỗi code. Đã bổ sung vào Contract §4 kèm ghi chú đây không phải đếm trùng.

Sau khi sửa, kỳ vọng của case 13 đổi thành **`3`** event. Con số `2` ban đầu sai vì tài liệu thiếu, không phải vì tính nhầm.

## 4.3 D3 — customer có doanh thu nhưng `booking_count = 0`

Phát hiện ở bước khảo sát, không phải từ 16 case. Chi tiết đầy đủ ở [`metric_verification_survey.md`](metric_verification_survey.md) §3.

Tóm tắt: Paid Transaction Scope chỉ đòi Booking cha **tồn tại và không `cancelled`**, **không** đòi Booking cha nằm trong Booking Count Scope. Nên một booking đặt trước cho tương lai, đã thanh toán, đóng góp doanh thu trong khi bản thân nó chưa được đếm. Kết quả mâu thuẫn với bảng câu hỏi nghiệp vụ §5 Business Definition.

Cần Lead quyết vì đụng định nghĩa nghiệp vụ. Ba hướng A/B/C, đề xuất **B**.

## 4.4 Ba chỗ tài liệu thiếu, phát hiện khi tính tay · ĐÃ SỬA

Hành vi đúng nhưng chưa ghi ở đâu; để nguyên thì người sau phải đọc code mới biết.

| Chỗ sửa | Nội dung đã thêm |
|---|---|
| Quyết định #10, #13 | Event đếm **theo ID**; số bản ghi bị loại đếm riêng ở `quarantined_*_count`. Bằng chứng: case 8 và 15 đều cho `issue_summary` = 1 nhưng `quarantined` = 2 |
| Contract §4 | `"0"` = không có giao dịch (case 1, 5) · `"0.00"` = có giao dịch, tổng bằng 0 (case 9). Là string nên hai giá trị khác nhau; so giá trị thì parse về `Decimal` trước |
| Ghi chú dưới bảng quyết định | Cách ly booking sinh **2** event. Event thứ hai dùng chung `orphan_transaction_booking` với lý do *"no matching Booking record"* — đọc lên như Team A gửi sai, trong khi `booking_id` **có tồn tại**, chỉ vừa bị pipeline cách ly. Đề xuất tách `parent_booking_quarantined` ở Sprint 2 |

Ngoài ra đã sửa quyết định **#12**: bỏ vế `city = null` vì `contracts/hotel.py` khai `city: str`, bản ghi thiếu `city` bị loại ở tầng parse nên nhánh đó không bao giờ chạy tới.

## 4.5 Bốn dự đoán trước khi chạy — đối chiếu lại

| # | Nội dung | Case | Kết quả |
|---|---|---|---|
| F1 | `feature_dataset.py` không `trim` `Hotel.city` | 13 | **Đã đóng** — KH3 trả `"Ha Noi"` đúng |
| F2 | `checks.py` không kiểm trùng `booking.id` | 14, 15 | **Đã đóng** — cả hai nhánh #13 chạy đúng |
| F4 | Ghi chú `amount: float` đã cũ | — | **Đã đóng** — Vương sửa thành `Decimal` |
| **F3** | `metrics.py` chưa làm tròn theo #14 | **16** | **Xác nhận** — thành **D1** |

Ba trong bốn đã được Vương đóng ở `46e882a` trước khi chạy. Dự đoán còn lại được chứng minh bằng số liệu thật.

---

# Phần 5 — Tóm tắt gửi review

| | |
|---|---|
| Case đã chạy | 16/16 |
| Case khớp toàn bộ 8 feature | **15/16** |
| Quyết định nghiệp vụ được phủ | **14/14** |
| Chênh lệch | **3** — D2 đã đóng, D1 và D3 còn mở |

## 5.1 Toàn xử lý — D1

`metrics.py` chia `Decimal` thuần, chưa làm tròn theo quyết định #14:

```
"33.33333333333333333333333333"   thay vì   "33.33"
"0.625"                            thay vì   "0.63"
```

Sửa bằng `quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)` ở bước cuối sau phép chia. Fixture chứng minh: `verification/case-16/`. Cần test cho **cả hai** customer — KH1 bắt lỗi *thiếu làm tròn*, KH2 bắt lỗi *sai chế độ*.

## 5.2 Vương quyết — D3 và quyết định #14

**D3** — chi tiết ở [`metric_verification_survey.md`](metric_verification_survey.md) §3, ba hướng A/B/C, đề xuất **B**. Đây là chỗ duy nhất trong cả đợt kiểm mà code làm đúng tài liệu nhưng kết quả mâu thuẫn với ý nghĩa nghiệp vụ, nên phải Lead quyết chứ không tự sửa.

**Quyết định #14 chưa vào `dev`.** Chốt 28/07 trên nhánh này, nên khi Vương review `S1-DATA-04`/`S1-DATA-05` ngày 29/07 đã không biết nó tồn tại. Hệ quả:

- `metrics.py` không có làm tròn → thành D1
- `business_definition.md` tick *"Implementation và test khớp tài liệu"* trong khi #14 chưa được implement
- `customer_dictionary.md:57` mô tả `avg_spending` không nhắc quy tắc làm tròn

Cả ba tự hết khi nhánh này merge về `dev` và D1 được sửa.

## 5.3 Đã tự xử lý, chỉ báo lại

Quyết định #12 (bỏ vế `null`), #10 và #13 (quy ước đếm event, hiệu ứng dây chuyền), Contract §4 (`orphan_booking_hotel`, phân biệt `"0"` với `"0.00"`). Đều thuộc `S1-ANL-01`/`S1-ANL-02`, chỉ ghi lại hành vi đã có, không đổi quyết định nghiệp vụ nào.

## 5.4 Chuyển tiếp Sprint 2

- Chạy lại khảo sát `Hotel.city` trên dữ liệu thật trước khi siết quy tắc gộp (#12)
- Phân bố `booking_count`/`total_revenue` chưa đủ đặt ngưỡng segmentation — điều kiện tiên quyết cho `B-02` Customer Score
- Tách `event_type` riêng cho Transaction mất parent do cách ly
- Bổ sung case 17 (booking tương lai đã thanh toán) vào bộ case
