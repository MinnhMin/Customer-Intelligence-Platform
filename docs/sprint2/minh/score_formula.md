# S2-DOC-03 — Score Formula cho RFM và Engagement

| Field | Value |
|---|---|
| **Task** | `S2-DOC-03` — Viết Score Formula cho RFM và Engagement |
| **Owner** | Nguyễn Tuấn Minh (Analytics Engineer) |
| **Reviewer** | Cao Đặng Quốc Vương (`S2-DOC-01`/`S2-DOC-03`); Nguyễn Khánh Toàn (khả năng tái lập, ánh xạ input/output) |
| **Status** | `APPROVED DRAFT — RFM-only scope-change` |
| **Formula version** | `sprint2-score-rfm-v1` |
| **Phụ thuộc** | Business Metrics Sprint 1 (`S1-ANL-01`), Customer Feature Dataset Contract (`S1-ANL-02`), Segmentation Framework (`S2-C360-01`) |
| **Đầu ra phục vụ** | `S2-DATA-02` (Scoring Pipeline), `S2-DATA-03` (Customer Score Dataset) |

> ### Phạm vi phê duyệt
> Lead đã duyệt bản v1 theo scope-change **RFM-only** vì Sprint 1 chưa có
> behavioral Engagement input. Không tự tạo Engagement proxy;
> `engagement_score = null` và `score_basis = "RFM_ONLY"`. Đây là approved draft,
> chưa phải production score. Tài liệu này không sửa source code, pipeline hoặc API.

---

## 1. Metadata

### 1.1. Mục tiêu kinh doanh

Score Formula approved draft sinh ba điểm thành phần Recency, Frequency và Monetary,
cùng một điểm tổng `customer_score`. `engagement_score` được giữ trong contract
nhưng để `null` cho tới khi có scope-change/dữ liệu phù hợp:

- **Voucher targeting** — chọn đúng nhóm nhận ưu đãi thay vì gửi đại trà.
- **Upsell** — nhận diện khách có giá trị/tiềm năng để đề xuất dịch vụ phù hợp.
- **Churn risk** — phát hiện khách có dấu hiệu rời bỏ để ưu tiên giữ chân.
- **VIP identification** — nhận diện khách giá trị cao nhất quán.

**Chiều phụ thuộc dữ liệu.** Nguồn đầu vào chung là **Customer Feature Dataset sau
pre-validation** (`S2-DATA-01`): dataset này là input **chung** cho **cả**
segmentation (`S2-C360-03`) và scoring (`S2-DATA-02`). Hai luồng chạy độc lập trên
**cùng một snapshot / `as_of_date`**; **không** luồng nào là input hay dependency
trực tiếp của luồng kia. **Customer Score Dataset** (`S2-DATA-03`) **kết hợp output
của cả hai luồng** — `segment` từ segmentation và các điểm `r/f/m/customer_score`
từ scoring — trên cùng snapshot / `as_of_date`, nên bản ghi cuối
**có cả field `segment`**. Đây là **nguồn dữ liệu cho Insight API** (`S2-ANL-02`)
**và Dashboard** (`S2-ANL-03`).

```text
Customer Feature Dataset (đã pre-validation)
        ├──> Segmentation (S2-C360-03) ─────────────> segment
        └──> Scoring RFM-only (S2-DATA-02) ──────────> r/f/m/customer_score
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
- **Metadata bắt buộc lưu cùng score:** `run_id`, `customer_id`, các điểm thành phần,
  `customer_score`, `engagement_score`, `score_basis`, `active_components`,
  `as_of_date`, `data_version`, `formula_version`.
- `as_of_date` tham chiếu trong tài liệu này dùng ví dụ `2026-07-23`
  (khớp worked example của `S1-ANL-04` và framework của `S2-C360-01`).

---

## 2. Input contract

Bốn thành phần contract và input nguồn của chúng. Mọi field đọc từ Customer Feature
Dataset của cùng snapshot; **không** đọc lại dữ liệu thô, **không** tính lại metric
Sprint 1.

| Thành phần | Field nguồn | Kiểu / Đơn vị | Scope & ý nghĩa | Null / default hợp lệ | Điều kiện được chấm điểm |
|---|---|---|---|---|---|
| **Recency** | `days_since_last_booking` | Integer / ngày | Booking Count Scope; số ngày từ `last_booking_date` đến `as_of_date` | `null` khi không có booking hợp lệ (giá trị hợp lệ, **không** phải lỗi) | Row đã qua pre-validation (`S2-DATA-01`) |
| **Frequency** | `booking_count` | Integer / booking | Booking Count Scope; `COUNT(DISTINCT booking.id)` | `0` khi không có booking | Row đã qua pre-validation |
| **Monetary** | `total_revenue` | String(Decimal) / USD | Paid Transaction Scope; `SUM(Transaction.amount)`, chỉ USD (quyết định #3) | `"0"` = không có transaction hợp lệ; `"0.00"` = có transaction nhưng tổng bằng 0 (khác nghĩa — xem `S1-ANL-02` §4) | Row đã qua pre-validation; `total_revenue` parse được Decimal và không âm |
| **Engagement** | *(chưa có input độc lập trong Sprint 1)* | — | Không active trong `sprint2-score-rfm-v1`; output `engagement_score = null`, `score_basis = "RFM_ONLY"` | `null` theo scope-change | `DEFERRED_BY_SCOPE_CHANGE` — xem §4 |

> **Lưu ý quan trọng về Engagement:** framework `S2-C360-01` (dòng 79–81) ghi rõ
> *"không tự tạo hoặc suy diễn `engagement_score` từ field không có trong dữ liệu"*.
> Vì vậy approved draft không tự tạo proxy; Engagement chỉ được kích hoạt khi có
> input, công thức và scope-change được duyệt riêng.

---

## 3. Công thức RFM

Kế thừa cấu trúc hai tầng đã đặc tả ở `S1-ANL-04` (Raw Metrics → Score 1–5). Các
threshold bên dưới được Lead duyệt cho **approved draft** và tái sử dụng bảng
thử nghiệm của `S1-ANL-04`; vẫn cần hiệu chỉnh trên dữ liệu Team A trước production.

### 3.1. Tầng 1 — Raw Metrics (kế thừa Sprint 1)

```text
recency_days   = days_since_last_booking          (null nếu chưa có booking hợp lệ)
frequency_cnt  = booking_count                     (0 nếu không có booking)
monetary_amt   = Decimal(total_revenue)            ("0" nếu không có transaction hợp lệ)
```

### 3.2. Tầng 2 — Score 1–5, hướng điểm và as-of date

Tất cả điểm là số nguyên `1..5`, tính tại `as_of_date` của snapshot. Không làm
tròn ở tầng score (đã là số nguyên rời rạc).

**Recency Score `r_score`** *(recency càng nhỏ → điểm càng cao)* — `APPROVED DRAFT`

| `recency_days` | `r_score` |
|---|:---:|
| ≤ 30 | 5 |
| 31 – 90 | 4 |
| 91 – 180 | 3 |
| 181 – 365 | 2 |
| > 365 **hoặc `null`** | 1 |

**Frequency Score `f_score`** *(đặt càng nhiều → điểm càng cao)* — `APPROVED DRAFT`

| `frequency_cnt` | `f_score` |
|---|:---:|
| ≥ 6 | 5 |
| 4 – 5 | 4 |
| 2 – 3 | 3 |
| 1 | 2 |
| 0 | 1 |

**Monetary Score `m_score`** *(chi càng nhiều → điểm càng cao)* — `APPROVED DRAFT`, USD-only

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
  `formula_version` (vd `sprint2-score-rfm-v1` → `-v2`). Score đã sinh phải lưu kèm
  `formula_version` để truy vết.
- **Tái lập:** cùng snapshot (`run_id`, `as_of_date`, `data_version`) + cùng
  `formula_version` phải cho **cùng** kết quả điểm, tất định.

> **Cảnh báo hiệu chỉnh Monetary:** trên fixture Sprint 1, `m_score` chỉ đạt tối đa
> 3 (doanh thu cao nhất 120.00 USD) và hai bậc 4–5 rỗng (`S1-ANL-05` §6.5). Các
> ngưỡng tiền đã được duyệt cho approved draft nhưng phải chạy lại trên dữ liệu
> Team A trước production. Xem thêm §8 về USD/VND.

---

## 4. Engagement Score — Deferred by scope change

Sprint 1 không có behavioral input độc lập cho Engagement. Lead đã duyệt scope
change để hoãn Engagement thay vì tự tạo proxy từ booking/profile fields, vì proxy
đó sẽ double-count với Recency/Frequency.

```text
engagement_score = null
score_basis = "RFM_ONLY"
active_components = ["R", "F", "M"]
```

`S2-DATA-02` không được sinh Engagement proxy hoặc dùng `w_e` trong
`sprint2-score-rfm-v1`. Việc bật Engagement sau này cần một scope-change/task được
duyệt, gồm input field, công thức, null handling, mapping về `1..5` và trọng số.

Đây là trạng thái approved draft, không phải production score RFME.

---

## 5. Customer Score tổng — approved RFM-only draft

### 5.1. Cấu trúc công thức

```text
raw = r_score + f_score + m_score
raw_min = 3
raw_max = 15
customer_score = ROUND_HALF_UP((raw - 3) / (15 - 3) * 100)
```

### 5.2. Trọng số — `APPROVED DRAFT`

`w_r = w_f = w_m = 1`; Engagement không thuộc `active_components` và không có
`w_e` trong `sprint2-score-rfm-v1`. Cách cộng ngang giữ nguyên tính dễ giải
thích của `rfm_sum` Sprint 1.

Nếu sau này Engagement được bật hoặc trọng số thay đổi, phải tạo formula version
mới và chạy lại toàn bộ score dataset.

### 5.3. Range và làm tròn — `APPROVED DRAFT`

`customer_score` nằm trong **0–100**, là số nguyên và dùng `ROUND_HALF_UP`.
Với RFM-only, `raw_min = 3` và `raw_max = 15`, nên customer không có booking
vẫn có thể nhận score `0` mà không bị coi là lỗi.
### Ký hiệu sử dụng

| Ký hiệu | Ý nghĩa |
|---|---|
| `Σ` | Phép cộng tất cả giá trị của các component đang dùng |
| `i` | Một component score thuộc `active_components` |
| `w_i` | Trọng số của component `i`; v1 dùng `w_r`, `w_f`, `w_m` bằng 1 |
| `score_i` | Điểm 1–5 của component `i` |
| `active_components` | Tập component đã được Lead phê duyệt và có score hợp lệ cho lần tính hiện tại |
| `raw` | Tổng điểm có trọng số thực tế của customer |
| `raw_min` | Tổng điểm thấp nhất có thể đạt với các component đang dùng |
| `raw_max` | Tổng điểm cao nhất có thể đạt với các component đang dùng |

**Ví dụ áp dụng** (`active_components = {R, F, M}`, `r=5, f=4, m=4`):

```text
raw     = 1×5 + 1×4 + 1×4 = 13
raw_min = 1×1 + 1×1 + 1×1 = 3
raw_max = 1×5 + 1×5 + 1×5 = 15

customer_score = ROUND_HALF_UP( (13 − 3) / (15 − 3) × 100 ) = ROUND_HALF_UP(83.33) = 83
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
  - **RFM, trọng số đều** (3 thành phần active, `w = 1`): `raw_min = 3`, `raw_max = 15`.
  - **Customer không có booking** (`r=f=m=1`): `raw = 3` và `customer_score = 0`.

- **Làm tròn:** `ROUND_HALF_UP` về số nguyên, khai báo tường minh (nhất quán
  quyết định #14 của Sprint 1 về `ROUND_HALF_UP`).

### 5.4. Khi một thành phần chưa thể tính

- Engagement thiếu theo scope-change đã duyệt: loại khỏi `active_components`, đặt
  `engagement_score = null` và ghi `score_basis = "RFM_ONLY"`; không dùng default
  giả để lấp chỗ.
- Nếu một thành phần thiếu **do dữ liệu lỗi/không hợp lệ** (vd revenue âm): row đó
  **không được chấm điểm** — chuyển sang reject/quarantine theo §6, không tạo score.
- Phân biệt hai trường hợp trên là bắt buộc: "chưa định nghĩa được" khác "dữ liệu
  không hợp lệ".

### 5.5. Versioning

Mọi thay đổi threshold, trọng số, range, quy tắc làm tròn hoặc định nghĩa
Engagement **bắt buộc** yêu cầu `formula_version` mới. `sprint2-score-rfm-v1` là
phiên bản approved draft hiện tại.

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
> quarantine phải có `customer_id`, `issue_types` và `reasons` (đúng cấu trúc
> `PreValidationResult.excluded`).

---

## 7. Ví dụ tái lập

> Các ví dụ dưới đây tính từ input field và `as_of_date`; chúng là test vector
> approved draft để `S2-DATA-03` đối soát sau này. Chúng chưa phải bằng chứng
> production dataset.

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
- `engagement_score = null`, `score_basis = "RFM_ONLY"` (Engagement deferred)

**Điểm component (minh họa công thức chuẩn hóa §5.3):**
- **R/F/M, 3 thành phần active, trọng số đều:** raw = 5+4+4 = 13, `raw_min = 3`,
  `raw_max = 15` → `(13 − 3)/(15 − 3)×100 = 83.33 → ROUND_HALF_UP = 83`.
- **RFM-only:** `engagement_score = null`, `score_basis = "RFM_ONLY"`,
  `customer_score = 83`.

**Disposition:** `approved_draft_scored_rfm_only` — customer đủ điều kiện tính
R/F/M theo `sprint2-score-rfm-v1`; output giữ `engagement_score = null` và
`score_basis = "RFM_ONLY"`. Đây chưa phải production evidence.

> Con số 83 là score vector approved draft, chưa phải production score.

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
- `engagement_score = null`, `score_basis = "RFM_ONLY"` (Engagement deferred)

**Điểm component (RFM-only, trọng số đều):** raw = 3 →
`(3 − 3)/(15 − 3)×100 = 0`.

**Disposition:** `approved_draft_scored_rfm_only` với `customer_score = 0`.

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
  `issue_types = ["negative_revenue"]`, `reasons = ["total_revenue is negative."]`
- **Lý do không chấm điểm:** tạo score từ một revenue âm sẽ là score giả; đúng
  nguyên tắc §6 — reject/quarantine kèm lý do.

### Test vector tổng hợp (để `S2-DATA-03` đối soát)

| `customer_id` | Input chính | `r` | `f` | `m` | Kỳ vọng disposition |
|---|---|:---:|:---:|:---:|---|
| 1001 | R=3, F=5, M=350.00 | 5 | 4 | 4 | `approved_draft_scored_rfm_only` (raw 13, score 83, Engagement deferred) |
| 1002 | R=null, F=0, M="0" | 1 | 1 | 1 | `approved_draft_scored_rfm_only` (raw 3, score 0, Engagement deferred) |
| 1003 | M="-10.00" | — | — | — | `quarantined` (`negative_revenue`) |

Trạng thái `approved_draft_scored_rfm_only` chỉ áp dụng cho bản draft hiện tại.
Production RFME cần một Engagement input/formula được duyệt trong tương lai.

---

## 8. Bảng phê duyệt của Lead

Các quyết định dưới đây mô tả trạng thái của approved draft và các điều kiện còn
mở trước production. `sprint2-score-rfm-v1` chỉ áp dụng cho RFM-only.

| Quyết định | Lựa chọn / Phương án | Đề xuất | Lý do nghiệp vụ | Người phê duyệt | Trạng thái |
|---|---|---|---|---|---|
| Threshold/normalization **R** | Giữ bảng `S1-ANL-04` (≤30…>365) | Giữ bảng Sprint 1 cho approved draft | Hiệu chỉnh production sau khi có dữ liệu Team A | Cao Đặng Quốc Vương | `APPROVED DRAFT` |
| Threshold/normalization **F** | Giữ bảng `S1-ANL-04` (≥6…0) | Giữ bảng Sprint 1 cho approved draft | Hiệu chỉnh production sau khi có dữ liệu Team A | Cao Đặng Quốc Vương | `APPROVED DRAFT` |
| Threshold/normalization **M** | Giữ bảng `S1-ANL-04` (>500…0) | Giữ USD-only và bảng Sprint 1 cho approved draft | Fixture chỉ đạt `m_score ≤ 3`; cần calibration production | Cao Đặng Quốc Vương | `APPROVED DRAFT` |
| Chính sách Monetary USD vs đổi scope | Giữ USD-only | Giữ USD-only ở v1 | Không thêm currency conversion trong scope này | Cao Đặng Quốc Vương | `APPROVED` |
| Định nghĩa **Engagement** | A: proxy / B: scope-change deferred | Chọn B, `engagement_score = null` | Sprint 1 chưa có behavioral input; tránh double-count R/F | Cao Đặng Quốc Vương | `APPROVED SCOPE-CHANGE` |
| Trọng số **R/F/M** | Ngang nhau / Monetary nặng hơn | `w_r = w_f = w_m = 1` | Trung lập, dễ giải thích | Cao Đặng Quốc Vương | `APPROVED DRAFT` |
| Range & làm tròn `customer_score` | 0–100 `ROUND_HALF_UP` | 0–100, `ROUND_HALF_UP` | Deterministic và khớp draft test vectors | Cao Đặng Quốc Vương | `APPROVED DRAFT` |
| Chính sách customer thiếu dữ liệu | Chấm null hợp lệ, quarantine lỗi | `recency=null` → `r_score=1`; lỗi revenue → quarantine | Phân biệt thiếu dữ liệu hợp lệ và DQ error | Cao Đặng Quốc Vương | `APPROVED DRAFT` |
| `formula_version` | `sprint2-score-rfm-v1` | Chốt version RFM-only | Bảo đảm truy vết & tái lập | Cao Đặng Quốc Vương | `APPROVED DRAFT` |

---

## 9. Checklist đối chiếu acceptance criteria `S2-DOC-03`

Acceptance criteria (`BACKLOG/SPRINT_2_SEGMENTATION_INSIGHT.md`, `S2-DOC-03`) sau
scope-change được Lead duyệt:
*"input field, R/F/M, Engagement deferred rõ ràng, as-of date, thang điểm, threshold hoặc chuẩn hóa, trọng số,
công thức tổng; cách xử lý null, booking trùng, revenue âm, dòng cách ly; phép tính
mẫu tái lập khớp Customer Score Dataset."*

### Đã đáp ứng trong draft này

- [x] Input field cho R/F/M được xác định và tham chiếu Business Metrics (§2, §3.1).
- [x] Engagement được ghi nhận `DEFERRED_BY_SCOPE_CHANGE`, không tự tạo proxy (§4).
- [x] As-of date, grain và snapshot consistency (§1.2).
- [x] Thang điểm 1–5 và hướng điểm cho R/F/M (§3.2).
- [x] Công thức RFM-only, trọng số `R=F=M=1`, range 0–100, `ROUND_HALF_UP` (§5).
- [x] Output có `run_id`, `active_components`, `engagement_score`, `score_basis` và `formula_version` (§1.2, §4).
- [x] Xử lý null (`recency=null` hợp lệ), `"0"` vs `"0.00"` (§3.3, §6).
- [x] Xử lý revenue âm/không parse, thiếu metadata, trùng row Feature Dataset và
      dòng quarantine — tham chiếu các event pre-validation hiện có (§6). Việc kiểm
      tra `booking.id` trùng ở nguồn cần Data Engineer xác nhận, chưa khẳng định.
- [x] Ví dụ tái lập + test vector cho `S2-DATA-03` (§7).
- [x] Versioning bằng `formula_version` (§3.3, §5.5).

### Còn chờ trước production

- [ ] Calibration threshold R/F/M trên dữ liệu Team A thật (§3.2, §8).
- [ ] Có behavioral input và scope-change mới nếu muốn bật Engagement (§4).

### Dependency sau đó cho `S2-DATA-02`

- `S2-DATA-02` (Scoring Pipeline, owner Toàn) implement R/F/M theo §3 và công thức
  RFM-only §5; output phải giữ `engagement_score = null` và `score_basis = "RFM_ONLY"`.
- Engagement chỉ được thêm vào `active_components` sau khi có input/formula và
  scope-change được duyệt; khi đó phải bump `formula_version`.
- **Không** claim khớp Customer Score Dataset cho tới khi `S2-DATA-03` chạy và đối
  soát bằng test vector §7.
