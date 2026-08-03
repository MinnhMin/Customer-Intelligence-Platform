# S2-DOC-03 — Score Formula cho RFM và Engagement

| Field | Value |
|---|---|
| **Task** | `S2-DOC-03` — Viết Score Formula cho RFM và Engagement |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Reviewer** | Cao Đặng Quốc Vương (`S2-DOC-01`/`S2-DOC-03`); Nguyễn Khánh Toàn (khả năng tái lập, ánh xạ input/output) |
| **Status** | `DRAFT — chờ Lead review` |
| **Formula version dự kiến** | `sprint2-score-v1` |
| **Phụ thuộc** | Business Metrics Sprint 1 (`S1-ANL-01`), Customer Feature Dataset Contract (`S1-ANL-02`), Segmentation Framework (`S2-C360-01`) |
| **Đầu ra phục vụ** | `S2-DATA-02` (Scoring Pipeline), `S2-DATA-03` (Customer Score Dataset) |

> ### Phạm vi tài liệu
> Đây là **draft định nghĩa công thức**, chưa phải rule production. Mọi threshold,
> trọng số, range và định nghĩa Engagement được đánh dấu `PENDING LEAD APPROVAL`
> đều là **đề xuất có lý do**, chưa được Lead phê duyệt. Tài liệu này **không**
> chuyển bất kỳ task nào sang `DONE` và **không** sửa source code, test, pipeline
> hay API contract.

---

## 1. Metadata

### 1.1. Mục tiêu kinh doanh

Score Formula sinh ra bốn điểm thành phần (Recency, Frequency, Monetary,
Engagement) và một điểm tổng `customer_score` để phục vụ trực tiếp bốn quyết định:

- **Voucher targeting** — chọn đúng nhóm nhận ưu đãi thay vì gửi đại trà.
- **Upsell** — nhận diện khách có giá trị/tiềm năng để đề xuất dịch vụ phù hợp.
- **Churn risk** — phát hiện khách có dấu hiệu rời bỏ để ưu tiên giữ chân.
- **VIP identification** — nhận diện khách giá trị cao nhất quán.

**Chiều phụ thuộc dữ liệu.** Nguồn đầu vào chung là **Customer Feature Dataset sau
pre-validation** (`S2-DATA-01`): dataset này là input **chung** cho **cả**
segmentation (`S2-C360-03`) và scoring (`S2-DATA-02`). Hai luồng chạy độc lập trên
**cùng một snapshot / `as_of_date`**; **không** luồng nào là input hay dependency
trực tiếp của luồng kia. **Customer Score Dataset** (`S2-DATA-03`) **kết hợp output
của cả hai luồng** — `segment` từ segmentation và các điểm `r/f/m/engagement/
customer_score` từ scoring — trên cùng snapshot / `as_of_date`, nên bản ghi cuối
**có cả field `segment`**. Đây là **nguồn dữ liệu cho Insight API** (`S2-ANL-02`)
**và Dashboard** (`S2-ANL-03`).

```text
Customer Feature Dataset (đã pre-validation)
        ├──> Segmentation (S2-C360-03) ─────────────> segment
        └──> Scoring RFM/Engagement (S2-DATA-02) ───> r/f/m/engagement/customer_score
                          │
        (kết hợp output của cả hai luồng, cùng snapshot / as_of_date)
                          ▼
             Customer Score Dataset (S2-DATA-03)   # gồm cả field `segment`
                          │
                          ▼
             Insight API (S2-ANL-02) + Dashboard (S2-ANL-03)
```

Hai luồng segmentation và scoring **không** phụ thuộc trực tiếp lẫn nhau; điểm gặp
duy nhất là bước kết hợp output vào Customer Score Dataset. Score phải giải thích
được và tái lập được, không phải "mô hình nhiều tham số".

### 1.2. Grain và snapshot

- **Grain:** `(customer_id, as_of_date)` — kế thừa nguyên vẹn Feature Dataset
  Contract (`S1-ANL-02`) và Segmentation Framework (`S2-C360-01`).
- **Snapshot consistency:** một lần chạy scoring phải dùng **cùng** `run_id`,
  `as_of_date` và `data_version`. Không trộn feature của các `run_id` /
  `as_of_date` / `data_version` khác nhau.
- **Metadata bắt buộc lưu cùng score:** `customer_id`, các điểm thành phần,
  `customer_score`, `as_of_date`, `data_version`, `formula_version`.
- `as_of_date` tham chiếu trong tài liệu này dùng ví dụ `2026-07-23`
  (khớp worked example của `S1-ANL-04` và framework của `S2-C360-01`).

---

## 2. Input contract

Bốn thành phần điểm và input nguồn của chúng. Mọi field đọc từ Customer Feature
Dataset của cùng snapshot; **không** đọc lại dữ liệu thô, **không** tính lại metric
Sprint 1.

| Thành phần | Field nguồn | Kiểu / Đơn vị | Scope & ý nghĩa | Null / default hợp lệ | Điều kiện được chấm điểm |
|---|---|---|---|---|---|
| **Recency** | `days_since_last_booking` | Integer / ngày | Booking Count Scope; số ngày từ `last_booking_date` đến `as_of_date` | `null` khi không có booking hợp lệ (giá trị hợp lệ, **không** phải lỗi) | Row đã qua pre-validation (`S2-DATA-01`) |
| **Frequency** | `booking_count` | Integer / booking | Booking Count Scope; `COUNT(DISTINCT booking.id)` | `0` khi không có booking | Row đã qua pre-validation |
| **Monetary** | `total_revenue` | String(Decimal) / USD | Paid Transaction Scope; `SUM(Transaction.amount)`, chỉ USD (quyết định #3) | `"0"` = không có transaction hợp lệ; `"0.00"` = có transaction nhưng tổng bằng 0 (khác nghĩa — xem `S1-ANL-02` §4) | Row đã qua pre-validation; `total_revenue` parse được Decimal và không âm |
| **Engagement** | *(chưa có input độc lập trong Sprint 1)* | — | Framework `S2-C360-01` xác nhận `engagement_score` **chưa tồn tại** ở Sprint 1 và phải được chốt tại `S2-DOC-03` | — | `PENDING LEAD APPROVAL` — xem §4 |

> **Lưu ý quan trọng về Engagement:** framework `S2-C360-01` (dòng 79–81) ghi rõ
> *"không tự tạo hoặc suy diễn `engagement_score` từ field không có trong dữ liệu"*.
> Vì vậy §4 chỉ nêu **phương án**, không tự chốt một proxy làm rule production.

---

## 3. Công thức RFM

Kế thừa cấu trúc hai tầng đã đặc tả ở `S1-ANL-04` (Raw Metrics → Score 1–5). Các
threshold bên dưới **tái sử dụng bảng thử nghiệm của `S1-ANL-04`** và giữ nguyên
trạng thái **chưa được Lead phê duyệt làm rule production** (framework `S2-C360-01`
§8 cấm dùng threshold experimental làm production khi chưa có quyết định mới).

### 3.1. Tầng 1 — Raw Metrics (kế thừa Sprint 1)

```text
recency_days   = days_since_last_booking          (null nếu chưa có booking hợp lệ)
frequency_cnt  = booking_count                     (0 nếu không có booking)
monetary_amt   = Decimal(total_revenue)            ("0" nếu không có transaction hợp lệ)
```

### 3.2. Tầng 2 — Score 1–5, hướng điểm và as-of date

Tất cả điểm là số nguyên `1..5`, tính tại `as_of_date` của snapshot. Không làm
tròn ở tầng score (đã là số nguyên rời rạc).

**Recency Score `r_score`** *(recency càng nhỏ → điểm càng cao)* — `PENDING LEAD APPROVAL`

| `recency_days` | `r_score` |
|---|:---:|
| ≤ 30 | 5 |
| 31 – 90 | 4 |
| 91 – 180 | 3 |
| 181 – 365 | 2 |
| > 365 **hoặc `null`** | 1 |

**Frequency Score `f_score`** *(đặt càng nhiều → điểm càng cao)* — `PENDING LEAD APPROVAL`

| `frequency_cnt` | `f_score` |
|---|:---:|
| ≥ 6 | 5 |
| 4 – 5 | 4 |
| 2 – 3 | 3 |
| 1 | 2 |
| 0 | 1 |

**Monetary Score `m_score`** *(chi càng nhiều → điểm càng cao)* — `PENDING LEAD APPROVAL`

| Điều kiện `monetary_amt` (USD) | `m_score` |
|---|:---:|
| `monetary_amt > 500.00` | 5 |
| `200.00 < monetary_amt ≤ 500.00` | 4 |
| `50.00 < monetary_amt ≤ 200.00` | 3 |
| `0 < monetary_amt ≤ 50.00` | 2 |
| `monetary_amt = 0` (`"0"` hoặc `"0.00"`) | 1 |

Điều kiện dùng bất đẳng thức đầy đủ, **không chồng lấp và không bỏ sót** mọi giá
trị Decimal (vd `50.01`, `50.05`, `200.005` đều rơi đúng một bậc).

### 3.3. Xử lý null, làm tròn, versioning, tái lập

- **Null của Recency:** `recency_days = null` được map thẳng về `r_score = 1`
  theo bảng, **không** loại row và **không** coi là lỗi. Đây là trạng thái hợp lệ
  của khách chưa có booking trong Booking Count Scope (`S1-ANL-02` §4).
- **`"0"` vs `"0.00"` của Monetary:** cả hai đều cho `m_score = 1` về mặt điểm,
  nhưng **phải giữ nguyên chuỗi gốc** trong dataset vì mang nghĩa khác nhau
  (không có transaction vs có transaction tổng 0). Không tự chuẩn hóa `"0.00"`→`"0"`.
- **Làm tròn:** score thành phần là số nguyên, không làm tròn. Việc làm tròn chỉ
  áp dụng cho `customer_score` tổng (§5).
- **Versioning:** mọi thay đổi threshold/hướng điểm/thang điểm bắt buộc bump
  `formula_version` (vd `sprint2-score-v1` → `-v2`). Score đã sinh phải lưu kèm
  `formula_version` để truy vết.
- **Tái lập:** cùng snapshot (`run_id`, `as_of_date`, `data_version`) + cùng
  `formula_version` phải cho **cùng** kết quả điểm, tất định.

> **Cảnh báo hiệu chỉnh Monetary:** trên fixture Sprint 1, `m_score` chỉ đạt tối đa
> 3 (doanh thu cao nhất 120.00 USD) và hai bậc 4–5 rỗng (`S1-ANL-05` §6.5). Các
> ngưỡng tiền vì vậy **chưa có căn cứ trên dữ liệu thật** và phải chạy lại trên
> dữ liệu Team A trước khi Lead chốt. Xem thêm §8 về USD/VND.

---

## 4. Engagement Score — Quyết định cần Lead phê duyệt

Sprint 1 **không có** field engagement độc lập. Không được tự chốt một proxy làm
rule production. Dưới đây là hai phương án để Lead quyết định.

### Phương án A — Engagement proxy từ dữ liệu hiện có

Xây `engagement_score` (1..5) từ các field đã có trong Feature Dataset, độc lập
tối đa với R và F.

- **Input đề xuất:** `first_booking_date` / `last_booking_date` (tenure — độ dài
  quan hệ), `favorite_hotel_id` (có/không có hotel gắn bó), và nhịp đặt phòng suy
  ra từ `booking_count` trên khoảng tenure.
- **Công thức đề xuất (nháp):**

  ```text
  tenure_days      = as_of_date - first_booking_date      (null nếu chưa có booking)
  booking_cadence  = booking_count / max(tenure_days/30, 1)   # booking mỗi tháng
  engagement_raw   = chuẩn hóa(booking_cadence, có favorite_hotel)
  engagement_score = map(engagement_raw -> 1..5)          # PENDING LEAD APPROVAL
  ```

- **Rủi ro double-count (phải nêu rõ với Lead):**
  - `booking_cadence` dùng `booking_count` → **trùng tín hiệu với Frequency**.
  - `tenure_days` dựa trên `first/last_booking_date` → **giao với Recency**.
  - Hệ quả: Engagement proxy có thể **cộng hưởng trùng** với R và F, làm điểm tổng
    thiên lệch cho khách hay đặt phòng. Nếu chọn A, nên (i) chọn field ít trùng
    nhất, hoặc (ii) giảm trọng số Engagement trong công thức tổng (§5).
- **Ưu điểm:** làm được ngay ở Sprint 2, không phụ thuộc Team A.
- **Nhược điểm:** không phản ánh gắn bó "thật" (đăng nhập, xem, tương tác) vì
  Sprint 1 không có event hành vi.
- **Trạng thái:** `PENDING LEAD APPROVAL` — công thức nháp ở trên **chưa** phải rule
  production.

**Tham số Lead phải chốt trước khi pipeline (`S2-DATA-02`) được implement Engagement:**

| # | Tham số | Cần chốt gì | Trạng thái |
|---|---|---|---|
| A1 | Feature đầu vào chính xác | Danh sách field cuối cùng dùng cho Engagement (tenure? cadence? favorite hotel?) | `PENDING` |
| A2 | Công thức tenure/cadence | Định nghĩa chính xác `tenure_days` và `booking_cadence` (đơn vị, mốc thời gian, cách chia) | `PENDING` |
| A3 | Xử lý `first_booking_date = null` | Quy tắc khi khách chưa có booking hợp lệ (tenure không xác định) | `PENDING` |
| A4 | Đóng góp của `favorite_hotel_id` | Có dùng làm tín hiệu không; nếu có thì `favorite_hotel_id = null` xử lý ra sao | `PENDING` |
| A5 | Cách chuẩn hóa | Phương pháp chuẩn hóa `engagement_raw` (quantile, min-max, hay rule ngưỡng) | `PENDING` |
| A6 | Ngưỡng map về `1..5` | Bảng ngưỡng cụ thể quy đổi `engagement_raw` sang `engagement_score` 1..5 | `PENDING` |
| A7 | Double-count với R/F | Chấp nhận trùng, hay khử trùng (chọn field ít trùng nhất / giảm trọng số) | `PENDING` |
| A8 | Trọng số Engagement | `w_e` trong công thức `customer_score` (§5) | `PENDING` |

**Kết luận:** trước khi **tất cả** tham số A1–A8 được Lead phê duyệt, `S2-DATA-02`
**không** được coi công thức Engagement ở trên là *implementable production formula*.
Công thức nháp chỉ để thảo luận, không code trực tiếp thành output production.

### Phương án B — Escalation / scope-change: hoãn Engagement (KHÔNG phải lựa chọn production ngang hàng với A)

Sprint 2 DoD cùng `S2-DATA-02` và `S2-DATA-03` yêu cầu **mỗi customer hợp lệ phải
có đủ** Recency, Frequency, Monetary, **Engagement** và `customer_score`. Vì vậy
việc bỏ Engagement **không** phải một phương án production ngang hàng với A — nó là
một **thay đổi phạm vi (scope-change) đối với acceptance criteria**, chỉ hợp lệ khi
được escalate và phê duyệt.

- **Điều kiện áp dụng:** chỉ được dùng nếu **Lead phê duyệt thay đổi acceptance
  criteria** (chấp nhận Engagement ở trạng thái `deferred`) **hoặc** có một **task
  chính thức trong backlog** để hoãn Engagement sang sau. Không có scope-change nào
  được duyệt thì B **không** được dùng.
- **Nếu chưa có scope-change:** `S2-DATA-02` **không được phát hành score
  production** theo phương án B — không phát hành Customer Score Dataset "RFM-only"
  như một kết quả production hợp lệ.
- **Lợi ích (giữ lại để cân nhắc):** Engagement khi có dữ liệu hành vi thực (login,
  session, lượt xem, click campaign, review…) sẽ đúng nghĩa, không double-count RFM;
  tránh đưa proxy chất lượng thấp vào production.
- **Rủi ro / hệ quả:** phương án B **block Sprint DoD hiện hành** vì thiếu một thành
  phần score bắt buộc; deliverable "bốn điểm RFM+Engagement" không đủ bốn cho tới
  khi có dữ liệu hành vi từ Team A.

> **Không chốt phương án production trong tài liệu này.** Xem bảng phê duyệt §8.

---

## 5. Customer Score tổng (đề xuất)

### 5.1. Cấu trúc công thức

```text
customer_score = normalize( w_r*r_score + w_f*f_score + w_m*m_score + w_e*engagement_score )
```

### 5.2. Trọng số — `PENDING LEAD APPROVAL`

| Phương án | Trọng số | Lý do |
|---|---|---|
| **Đề xuất mặc định v1** | `w_r = w_f = w_m = w_e = 1` (ngang nhau) | Dễ giải thích, trung lập; khớp cách `rfm_sum` cộng ngang của Sprint 1 |
| Thay thế | Monetary/Engagement nặng hơn (vd `w_m = 2`) | Mô hình khách sạn thường ưu tiên giá trị chi tiêu (`S1-ANL-05` §6.3) |

Chỉ khi có **scope-change được Lead duyệt** theo Phương án B (§4) mới đặt `w_e = 0`
/ loại Engagement khỏi `active_components` và ghi rõ `score_basis = "RFM_only"`. Khi
chưa có scope-change, đây **không** phải cấu hình production hợp lệ.

### 5.3. Range và làm tròn — `PENDING LEAD APPROVAL`

- **Đề xuất range:** chuẩn hóa `customer_score` về **0–100** (số nguyên).
  Lý do: demo Sprint Review và ví dụ API (`GET /customer/1001/segment` →
  `{"segment":"VIP","score":94}` trong Sprint Book / `S2-ANL-01`) kỳ vọng thang
  0–100.
### Ký hiệu sử dụng

| Ký hiệu | Ý nghĩa |
|---|---|
| `Σ` | Phép cộng tất cả giá trị của các component đang dùng |
| `i` | Một component score, thuộc `R` (Recency), `F` (Frequency), `M` (Monetary), hoặc `E` (Engagement) |
| `w_i` | Trọng số của component `i`; ví dụ `w_r`, `w_f`, `w_m`, `w_e` |
| `score_i` | Điểm 1–5 của component `i` |
| `active_components` | Tập component đã được Lead phê duyệt và có score hợp lệ cho lần tính hiện tại |
| `raw` | Tổng điểm có trọng số thực tế của customer |
| `raw_min` | Tổng điểm thấp nhất có thể đạt với các component đang dùng |
| `raw_max` | Tổng điểm cao nhất có thể đạt với các component đang dùng |

**Ví dụ áp dụng** (`active_components = {R, F, M, E}`, mọi trọng số bằng 1, `r=5, f=4, m=4, e=3`):

```text
raw     = 1×5 + 1×4 + 1×4 + 1×3 = 16
raw_min = 1×1 + 1×1 + 1×1 + 1×1 = 4
raw_max = 1×5 + 1×5 + 1×5 + 1×5 = 20

customer_score = ROUND_HALF_UP( (16 − 4) / (20 − 4) × 100 ) = ROUND_HALF_UP(75) = 75
```

- **Công thức chuẩn hóa tổng quát (đúng với mọi bộ trọng số, tất định):**

  ```text
  # active_components = các thành phần score ĐÃ được Lead phê duyệt VÀ có score hợp lệ
  # score_i ∈ {1..5}

  raw     = Σ ( w_i × score_i )   với i ∈ active_components
  raw_min = Σ ( w_i × 1 )         với i ∈ active_components
  raw_max = Σ ( w_i × 5 )         với i ∈ active_components

  customer_score = ROUND_HALF_UP( (raw − raw_min) / (raw_max − raw_min) × 100 )
  ```

  **Ràng buộc bắt buộc:** chỉ chấp nhận trọng số **không âm** (`w_i ≥ 0`); phải có
  **ít nhất một** component active; và `raw_max > raw_min`. Nếu `raw_max = raw_min`
  (vd mọi trọng số bằng 0) thì công thức **không xác định** và phải **báo lỗi**,
  không tự trả `0`.

- **Ví dụ minh họa nhanh (thay số vào công thức tổng quát):**
  - **RFME, trọng số đều** (`w = 1` cho cả 4): `raw_min = 4`, `raw_max = 20`.
  - **RFM, trọng số đều** (3 thành phần active, `w = 1`): `raw_min = 3`, `raw_max = 15`.
  - **Trọng số lệch** (`w_m = 2`, các thành phần khác `= 1`, đủ 4 thành phần):
    `raw_min = (1+1+2+1)×1 = 5`, `raw_max = (1+1+2+1)×5 = 25`.

- **Làm tròn:** `ROUND_HALF_UP` về số nguyên, khai báo tường minh (nhất quán
  quyết định #14 của Sprint 1 về `ROUND_HALF_UP`).

### 5.4. Khi một thành phần chưa thể tính

- Nếu một thành phần thiếu **do định nghĩa chưa chốt VÀ đã có scope-change được
  Lead duyệt** (vd Engagement theo Phương án B §4): loại thành phần đó khỏi
  `active_components`, và **ghi rõ** `score_basis` (vd `"RFM_only"`) cùng lý do
  trong output; không dùng default giả để lấp chỗ. Khi **chưa** có scope-change,
  đây **không** phải trạng thái production hợp lệ — Engagement vẫn là thành phần
  bắt buộc theo DoD.
- Nếu một thành phần thiếu **do dữ liệu lỗi/không hợp lệ** (vd revenue âm): row đó
  **không được chấm điểm** — chuyển sang reject/quarantine theo §6, không tạo score.
- Phân biệt hai trường hợp trên là bắt buộc: "chưa định nghĩa được" khác "dữ liệu
  không hợp lệ".

### 5.5. Versioning

Mọi thay đổi threshold, trọng số, range, quy tắc làm tròn hoặc định nghĩa
Engagement **bắt buộc** yêu cầu `formula_version` mới. `sprint2-score-v1` là phiên
bản draft đầu tiên; chỉ tăng version sau khi Lead phê duyệt thay đổi tương ứng.

---

## 6. Validation và quarantine

Score chỉ được tính cho row đã qua pre-validation (`S2-DATA-01`,
`src/customer_intelligence/quality/prevalidation.py`). Nguyên tắc tối cao:
**không tạo score giả bằng default cho row không đủ điều kiện** — row đó phải bị
reject/quarantine kèm lý do truy vết được.

| Trường hợp | Nguồn phát hiện | Xử lý ở tầng scoring |
|---|---|---|
| `total_revenue` / `avg_spending` âm | pre-validation `negative_revenue` → `row_quarantine` | Không chấm điểm; giữ nguyên quarantine, ghi lý do |
| `total_revenue` / `avg_spending` không parse được Decimal | pre-validation `invalid_revenue_format` → `row_quarantine` | Không chấm điểm; giữ nguyên quarantine |
| Thiếu metadata bắt buộc (`customer_id`, `as_of_date`, `data_version`) | pre-validation `missing_required_feature` → `row_quarantine` | Không chấm điểm; không thể gắn snapshot → quarantine |
| Feature Dataset row trùng — `customer_id` lặp trong batch pre-validation | pre-validation `duplicate_feature_row` → `row_quarantine` | Không chấm điểm cho các row trùng grain; ghi lý do. Đây là kiểm tra trùng **row Feature Dataset**, **không** phải phát hiện trực tiếp `booking.id` trùng ở nguồn |
| Feature input scoring không hợp lệ (vd `booking_count` âm, kiểu sai) | Kiểm tra tại scoring | Reject/quarantine kèm field lỗi, không ép về default |
| `days_since_last_booking = null` | Hợp lệ (khách không có booking hợp lệ) | **Tính component bình thường**: `r_score = 1`; **không** quarantine (row đủ điều kiện) |
| Row bị Sprint 1 hoặc pre-validation loại/cách ly | Data Quality Report / pre-validation `excluded` | Không đưa vào scoring; đối soát số dòng ở `S2-DATA-04` |

> **Về "booking trùng":** event pre-validation hiện có là `duplicate_feature_row`,
> phát hiện `customer_id` **lặp trong batch** — tức trùng ở grain của Feature Dataset
> `(customer_id, as_of_date)`, **không** phải kiểm tra trực tiếp `booking.id` trùng.
> Việc phát hiện booking duplicate ở **dữ liệu nguồn / audit Sprint 1** cần **Data
> Engineer xác nhận** trước khi đánh dấu `S2-DATA-01` hoàn tất; tài liệu này không
> khẳng định điều đó đã xong.

> **Đối soát số dòng (bàn giao cho `S2-DATA-03`/`S2-DATA-04`):**
> `số dòng đầu vào = số dòng đủ điều kiện tính score + số dòng reject/quarantine`. Mỗi dòng
> quarantine phải có `customer_id`, `issue_types` và `reason` (đúng cấu trúc
> `PreValidationResult.excluded`).

---

## 7. Ví dụ tái lập

> Các ví dụ dưới đây tính từ input field và `as_of_date`; chúng **là test vector
> đề xuất** để `S2-DATA-03` đối soát sau này. **Không** tuyên bố khớp Customer Score
> Dataset vì `S2-DATA-03` chưa hoàn thành.

### Ví dụ 1 — Customer hợp lệ có booking và revenue

**Input** (`as_of_date = 2026-07-23`, `data_version = sprint1`):

```json
{ "customer_id": 1001, "booking_count": 5, "total_revenue": "350.00",
  "last_booking_date": "2026-07-20", "first_booking_date": "2026-01-10",
  "days_since_last_booking": 3, "favorite_hotel_id": 10 }
```

**Tính từng thành phần:**

- `recency_days = 3` → ≤ 30 → **`r_score = 5`**
- `frequency_cnt = 5` → khoảng 4–5 → **`f_score = 4`**
- `monetary_amt = 350.00` → `200.00 < 350.00 ≤ 500.00` → **`m_score = 4`**
- `engagement_score` → **`PENDING`** (phụ thuộc quyết định §4)

**Điểm component (minh họa công thức chuẩn hóa §5.3):**
- **R/F/M, 3 thành phần active, trọng số đều:** raw = 5+4+4 = 13, `raw_min = 3`,
  `raw_max = 15` → `(13 − 3)/(15 − 3)×100 = 83.33 → ROUND_HALF_UP = 83`.
- **RFME, đủ 4 thành phần:** **chưa tính được** cho tới khi Engagement được định
  nghĩa (§4) và trọng số được duyệt (§5.2). `customer_score = PENDING`.

**Disposition:** `eligible_for_rfm_component_calculation` — customer đủ điều kiện
để **tính các component R/F/M** (phục vụ minh họa/đối soát), nhưng **chưa** có
`customer_score` production. Chỉ chuyển sang `scored` khi (1) Engagement được Lead
phê duyệt (đủ RFME), **hoặc** (2) có scope-change chính thức cho phép RFM-only (§4).

> Con số 83 ở trên **chỉ minh họa công thức chuẩn hóa** trên các component R/F/M,
> **không** phải `customer_score` production hợp lệ.

### Ví dụ 2 — Customer có `booking_count = 0`, recency null

**Input:**

```json
{ "customer_id": 1002, "booking_count": 0, "total_revenue": "0",
  "last_booking_date": null, "first_booking_date": null,
  "days_since_last_booking": null, "favorite_hotel_id": null }
```

**Tính từng thành phần:**

- `recency_days = null` → **`r_score = 1`** (null hợp lệ, không quarantine)
- `frequency_cnt = 0` → **`f_score = 1`**
- `monetary_amt = "0"` → **`m_score = 1`**
- `engagement_score` → **`PENDING`**

**Điểm component (minh họa, R/F/M 3 thành phần active, trọng số đều):** raw = 3 →
`(3 − 3)/(15 − 3)×100 = 0` (chỉ minh họa công thức; xem lưu ý ở Ví dụ 1).

**Disposition:** `eligible_for_rfm_component_calculation` — như Ví dụ 1, chưa có
`customer_score` production.

**Ghi chú:** `booking_count = 0` **không** đồng nghĩa `New Customer` (framework
`S2-C360-01` §5.3) và `days_since_last_booking = null` là dữ liệu hợp lệ. Row này
**đủ điều kiện tính component** (không bị quarantine).

### Ví dụ 3 — Customer bị quarantine do revenue âm

**Input:**

```json
{ "customer_id": 1003, "booking_count": 2, "total_revenue": "-10.00",
  "days_since_last_booking": 40, "as_of_date": "2026-07-23", "data_version": "sprint1" }
```

**Kết quả:** pre-validation (`S2-DATA-01`) phát hiện `total_revenue` âm →
`event_type = negative_revenue`, `action = row_quarantine`.

- **Không** tính `r/f/m/engagement`, **không** sinh `customer_score`.
- Ghi vào danh sách quarantine: `customer_id = 1003`,
  `issue_types = ["negative_revenue"]`, `reason = "total_revenue is negative."`
- **Lý do không chấm điểm:** tạo score từ một revenue âm sẽ là score giả; đúng
  nguyên tắc §6 — reject/quarantine kèm lý do.

### Test vector tổng hợp (để `S2-DATA-03` đối soát)

| `customer_id` | Input chính | `r` | `f` | `m` | Kỳ vọng disposition |
|---|---|:---:|:---:|:---:|---|
| 1001 | R=3, F=5, M=350.00 | 5 | 4 | 4 | `eligible_for_rfm_component_calculation` (R/F/M raw 13; chưa có `customer_score` production tới khi đủ RFME hoặc có scope-change) |
| 1002 | R=null, F=0, M="0" | 1 | 1 | 1 | `eligible_for_rfm_component_calculation` (R/F/M raw 3) |
| 1003 | M="-10.00" | — | — | — | `quarantined` (`negative_revenue`) |

Trạng thái `scored` chỉ dùng khi output có **đủ RFME** hoặc đã có **scope-change
được Lead phê duyệt** cho RFM-only (§4); trước đó các customer hợp lệ chỉ ở trạng
thái `eligible_for_rfm_component_calculation`.

---

## 8. Bảng phê duyệt của Lead

Mọi mục chưa chốt ở trạng thái `PENDING`. `sprint2-score-v1` chỉ được coi là rule
production sau khi các mục P0 dưới đây được phê duyệt.

| Quyết định | Lựa chọn / Phương án | Đề xuất | Lý do nghiệp vụ | Người phê duyệt | Trạng thái |
|---|---|---|---|---|---|
| Threshold/normalization **R** | Giữ bảng `S1-ANL-04` (≤30…>365) / hiệu chỉnh trên dữ liệu thật | Giữ tạm bảng S1-ANL-04 | Đã hiệu chỉnh trên fixture; cần xác nhận trên dữ liệu Team A | Cao Đặng Quốc Vương | `PENDING` |
| Threshold/normalization **F** | Giữ bảng `S1-ANL-04` (≥6…0) / hiệu chỉnh | Giữ tạm bảng S1-ANL-04 | Phân bố booking thực tế chưa xác nhận | Cao Đặng Quốc Vương | `PENDING` |
| Threshold/normalization **M** | Giữ bảng `S1-ANL-04` (>500…0) / hiệu chỉnh | **Chạy lại trên dữ liệu thật** | Fixture chỉ đạt `m_score ≤ 3`, bậc 4–5 rỗng (`S1-ANL-05` §6.5) | Cao Đặng Quốc Vương | `PENDING` |
| Chính sách Monetary USD vs đổi scope | Giữ USD-only (quyết định #3) / gỡ giới hạn, quy đổi VND | Giữ USD-only ở v1 | Chưa có nguồn tỷ giá & câu trả lời Team A (`S1-ANL-05` §7) | Cao Đặng Quốc Vương + Team A | `PENDING` |
| Định nghĩa **Engagement** | A: proxy từ dữ liệu hiện có / B: cần scope-change được duyệt; nếu không sẽ block Sprint DoD; nếu không, B block Sprint DoD | Cần Lead chọn | A có rủi ro double-count R/F; B khiến Engagement `deferred` | Cao Đặng Quốc Vương | `PENDING` |
| Trọng số **R/F/M/E** | Ngang nhau / Monetary–Engagement nặng hơn | Ngang nhau ở v1 | Trung lập, dễ giải thích | Cao Đặng Quốc Vương | `PENDING` |
| Range & làm tròn `customer_score` | 0–100 `ROUND_HALF_UP` / thang khác | 0–100, `ROUND_HALF_UP` | Khớp kỳ vọng API/demo (`score: 94`) | Cao Đặng Quốc Vương | `PENDING` |
| Chính sách customer thiếu dữ liệu | Chấm điểm với null hợp lệ / gắn cờ riêng | Chấm điểm; phân biệt null-hợp-lệ vs lỗi | `booking_count=0`, `recency=null` là hợp lệ; revenue âm là lỗi | Cao Đặng Quốc Vương | `PENDING` |
| `formula_version` | `sprint2-score-v1` | Chốt tên khi các mục trên được duyệt | Bảo đảm truy vết & tái lập | Cao Đặng Quốc Vương | `PENDING` |

---

## 9. Checklist đối chiếu acceptance criteria `S2-DOC-03`

Acceptance criteria (`BACKLOG/SPRINT_2_SEGMENTATION_INSIGHT.md`, `S2-DOC-03`):
*"input field, R/F/M/E, as-of date, thang điểm, threshold hoặc chuẩn hóa, trọng số,
công thức tổng; cách xử lý null, booking trùng, revenue âm, dòng cách ly; phép tính
mẫu tái lập khớp Customer Score Dataset."*

### Đã đáp ứng trong draft này

- [x] Input field cho R/F/M được xác định và tham chiếu Business Metrics (§2, §3.1).
- [x] As-of date, grain và snapshot consistency (§1.2).
- [x] Thang điểm 1–5 và hướng điểm cho R/F/M (§3.2).
- [x] Công thức tổng đề xuất, range 0–100, quy tắc làm tròn (§5).
- [x] Xử lý null (`recency=null` hợp lệ), `"0"` vs `"0.00"` (§3.3, §6).
- [x] Xử lý revenue âm/không parse, thiếu metadata, trùng row Feature Dataset và
      dòng quarantine — tham chiếu các event pre-validation hiện có (§6). Việc kiểm
      tra `booking.id` trùng ở nguồn cần Data Engineer xác nhận, chưa khẳng định.
- [x] Ví dụ tái lập + test vector cho `S2-DATA-03` (§7).
- [x] Versioning bằng `formula_version` (§3.3, §5.5).

### Còn chờ Lead phê duyệt (`PENDING`)

- [ ] Threshold R/F/M chính thức trên dữ liệu thật (§3.2, §8).
- [ ] Định nghĩa Engagement — Phương án A hoặc B (§4, §8).
- [ ] Trọng số R/F/M/E và range/làm tròn cuối cùng (§5, §8).
- [ ] Chính sách Monetary USD/VND (§8).
- [ ] Chốt `formula_version = sprint2-score-v1` (§8).

### Dependency sau đó cho `S2-DATA-02`

- `S2-DATA-02` (Scoring Pipeline, owner Toàn) có thể **bắt đầu implement khung
  R/F/M** dựa trên §3 với threshold gắn cờ `PENDING` (tách threshold khỏi logic để
  đổi số không sửa code — mẫu `TIER_THRESHOLDS` của `S1-ANL-05`).
- **Engagement và trọng số tổng** chờ Lead chốt §4/§5 trước khi `S2-DATA-02` sinh
  `customer_score` cuối; trước đó pipeline chỉ nên xuất R/F/M + `score_basis`.
- **Không** claim khớp Customer Score Dataset cho tới khi `S2-DATA-03` chạy và đối
  soát bằng test vector §7.
