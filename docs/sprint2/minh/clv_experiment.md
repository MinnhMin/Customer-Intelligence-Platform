# S2-ANL-06 (Bonus) — Thử nghiệm CLV đơn giản (Simple CLV estimate)

| Field | Value |
|---|---|
| **Task** | `S2-ANL-06` — Tính Customer Lifetime Value (CLV) ở mức đơn giản |
| **Owner** | Nguyễn Tuấn Minh |
| **Priority** | P2 (Bonus Challenge) |
| **Formula version** | `s2-clv-simple-v1` |
| **Phụ thuộc** | Sprint 2 DoD; `S2-DATA-01` (eligible), Customer Feature Dataset (Sprint 1) |
| **Trạng thái** | Experiment — **không** phải production CLV |

> ### Phạm vi
> Đây là **ước lượng rule-based mang tính khám phá (exploratory revenue proxy)**. **KHÔNG**
> phải predictive CLV, **KHÔNG** phải net-profit CLV, **KHÔNG** đã backtest. Module chỉ
> **đọc** artifact đã publish và **ghi output riêng** dưới `sprint2/clv/<run_id>` (runtime,
> không commit). **Không** sửa Rule-based segmentation, Score Formula, Customer Score Dataset,
> Insight API, Dashboard, API contract hay K-Means experiment. Chỉ dùng thư viện chuẩn Python
> (`Decimal`, `datetime`) — **không thêm dependency**.

---

## 1. Mục tiêu, consumer và non-goals

**Mục tiêu.** Với mỗi customer eligible, ước lượng ba giá trị **tách biệt**:
- `historical_value`: revenue đã tạo tới `as_of_date` (= `total_revenue`);
- `projected_future_value`: revenue ước tính trong **horizon 12 tháng** theo rule minh bạch;
- `clv_simple_total = historical_value + projected_future_value`.

**Consumer.** Marketing/CRM để **ưu tiên retention/campaign** (khách nào đáng đầu tư giữ
chân/chăm sóc). Đây là input tham khảo, **không tự động ra quyết định**.

**Non-goals.** Không thay score/segment/API/Dashboard; không phải mô hình dự báo; không có
margin/chi phí (không phải net-profit); không thay quyết định segmentation bắt buộc.

---

## 2. Input, lineage và chống leakage

Core calculation **chỉ** phụ thuộc:
- **Customer Feature Dataset** của `SOURCE_RUN_ID`
  (`output_dir/<source_run_id>/customer_feature_dataset.json`);
- **`prevalidation_result.json`** của `PREVALIDATION_RUN_ID` (S2-DATA-01) để lấy
  `eligible_customer_ids`.

Kiểm lineage trước khi chạy: pre-validation phải `status == "COMPLETE"`,
`source_run_id == source_run_id` truyền vào và checksum Feature Dataset phải khớp checksum đã
ghi trong pre-validation. Chỉ tính customer trong `eligible_customer_ids`;
customer eligible nhưng **thiếu feature row** → **fail fast**, không âm thầm bỏ.

**Không phụ thuộc Customer Score Dataset** trong core calculation (phân tích CLV theo segment
là optional, ngoài scope này).

**Chống leakage — KHÔNG dùng làm input:** `segment`, `rule_id`, `rule_version`,
`customer_score`, điểm R/F/M, và K-Means cluster. Input chỉ gồm: `total_revenue`,
`avg_spending`, `booking_count`, `first_booking_date`, `last_booking_date`,
`days_since_last_booking`, `as_of_date`.

---

## 3. Công thức v1 (`s2-clv-simple-v1`)

Hằng số: `HORIZON_MONTHS = 12`, `DAYS_PER_MONTH = Decimal("30.4375")`.

| Giá trị | Đơn vị |
|---|---|
| `historical_value`, `avg_spending`, `projected_future_value`, `clv_simple_total` | USD; `avg_spending` là USD trên mỗi booking có paid transaction hợp lệ |
| `observation_days`, `days_since_last_booking` | ngày |
| `observation_months`, `horizon_months` | tháng |
| `historical_booking_rate` | booking/tháng |
| `expected_future_bookings` | số booking kỳ vọng |
| `activity_multiplier` | không đơn vị |

Với customer có **booking hợp lệ và paid transaction hợp lệ**:

```text
observation_days        = (as_of_date - first_booking_date).days + 1
observation_months      = max(1, observation_days / 30.4375)
historical_booking_rate = booking_count / observation_months

activity_multiplier:
  days_since_last_booking <= 90   => 1.00   (RECENCY_0_90)
  91..180                          => 0.50   (RECENCY_91_180)
  181..365                         => 0.20   (RECENCY_181_365)
  > 365                            => 0.00   (RECENCY_OVER_365)

expected_future_bookings = historical_booking_rate × 12 × activity_multiplier
projected_future_value   = avg_spending × expected_future_bookings
historical_value         = total_revenue
clv_simple_total         = historical_value + projected_future_value
```

**Ví dụ tính** (`first_booking_date=2026-01-10`, `as_of_date=2026-07-23`,
`booking_count=5`, `avg_spending=70.00`, `days_since_last_booking=3`,
`total_revenue=350.00`):

```text
observation_days   = 194 + 1 = 195
observation_months = 195 / 30.4375 = 6.4066
booking_rate       = 5 / 6.4066 = 0.7804
multiplier         = 1.00 (recency 3 <= 90)
expected_bookings  = 0.7804 × 12 × 1.00 = 9.3654
projected          = 70.00 × 9.3654 = 655.58
historical         = 350.00
clv_simple_total   = 350.00 + 655.58 = 1005.58   (reason: RECENCY_0_90)
```

**Rounding policy** (tính toán giữ `Decimal` đầy đủ, chỉ round khi serialize):
- tiền: 2 chữ số thập phân, `ROUND_HALF_UP`;
- `historical_booking_rate`, `observation_months`, `expected_future_bookings`: 4 chữ số.

---

## 4. Quy tắc biên và trường hợp không dự phóng

**Validation (fail fast bằng `CLVExperimentError`):** `total_revenue` bắt buộc parse được
`Decimal` hữu hạn, không âm; `avg_spending` cho phép null, nếu có phải hữu hạn không âm;
`booking_count` integer không âm; date parse được ISO; `booking_count > 0` mà thiếu
`first_booking_date`/`last_booking_date` → lỗi; date sau `as_of_date` → lỗi; nếu có cả
`last_booking_date` và `days_since_last_booking` mà không nhất quán với `as_of_date` → lỗi.
**Không** silently drop customer eligible lỗi.

**Hợp lệ nhưng không đủ tín hiệu dự phóng** (giữ `historical_value`, projection = 0):

| Điều kiện | `projection_reason` | Kết quả |
|---|---|---|
| `booking_count == 0` **hoặc** `days_since_last_booking is null` | `NO_VALID_BOOKING_ACTIVITY_FOR_PROJECTION` | `projected = 0.00`, `expected = 0.0000`, `observation_months/rate/multiplier = null` |
| `avg_spending is null` (có booking) | `NO_VALID_PAID_TRANSACTION_FOR_PROJECTION` | như trên |

Thứ tự ưu tiên: kiểm **booking activity trước**, rồi mới đến `avg_spending`.

**Trường hợp đặc biệt `booking_count = 0` nhưng `total_revenue > 0`:** đây là **state hợp
lệ** vì Booking Count Scope và Paid Transaction Scope độc lập trong Feature Dataset contract.
Giữ nguyên `historical_value = total_revenue`, `projected = 0.00`. **Tuyệt đối không** tự tính
`avg_spending = total_revenue / booking_count` (sai scope + chia cho 0).

> Lưu ý: `RECENCY_OVER_365` (recency > 365) là **có dự phóng** nhưng multiplier `0.00` nên
> `projected = 0.00` — khác với hai reason no-projection ở trên (vẫn tính được
> `observation_months`/`rate`).

---

## 5. Cách chạy (CLI) và vị trí artifact

Chỉ dùng thư viện chuẩn — không cần cài extra nào:

```powershell
python -m customer_intelligence.cli run-sprint2-clv-experiment `
  --source-run-id <SOURCE_RUN_ID> `
  --prevalidation-run-id <PREVALIDATION_RUN_ID>
```

Output là **runtime artifact, không commit** (dưới `data/output` / `data/reports` đã
`.gitignore`):
- `data/output/sprint2/clv/<clv_run_id>/customer_clv_simple.json`
- `data/reports/sprint2/clv/<clv_run_id>/clv_experiment_report.json`

Để có snapshot demo, sinh reconciliation fixture trước (xem
[Reconciliation Implementation Evidence](reconciliation_implementation.md)); lấy
`SOURCE_RUN_ID` và `PREVALIDATION_RUN_ID` (field `prevalidation_run_id` trong
`score_dataset_result.json`).

---

## 6. Cách đọc output/report

**`customer_clv_simple.json`** — mỗi customer eligible một row:

```json
{
  "customer_id": 1001,
  "historical_value": "350.00",
  "avg_spending": "70.00",
  "observation_months": "6.4066",
  "historical_booking_rate": "0.7804",
  "horizon_months": 12,
  "activity_multiplier": "1.00",
  "expected_future_bookings": "9.3654",
  "projected_future_value": "655.58",
  "clv_simple_total": "1005.58",
  "projection_reason": "RECENCY_0_90",
  "source_run_id": "...",
  "prevalidation_run_id": "...",
  "as_of_date": "2026-07-23",
  "data_version": "sprint1",
  "formula_version": "s2-clv-simple-v1"
}
```

Với no-projection: `observation_months`/`historical_booking_rate`/`activity_multiplier` là
`null`, còn tiền và `expected_future_bookings` rõ ràng bằng 0.

**`clv_experiment_report.json`** gồm: `run_id`, lineage source/prevalidation,
`formula_version`, `config` (horizon, days-per-month, bảng multiplier, rounding), tổng eligible,
số có projection và số no-projection theo reason, `summary` (min/median/p75/p90/max/total cho
`historical_value`, `projected_future_value`, `clv_simple_total`), `disclaimer`, và
`reproducibility_checksum`.

**Kết quả trên reconciliation fixture (100 customer, mock — không phải production):**

| Chỉ số | eligible | có projection | no-projection |
|---|---:|---:|---:|
| Số customer | 100 | 65 | 35 (`NO_VALID_BOOKING_ACTIVITY_FOR_PROJECTION`) |

| Summary | min | median | p75 | p90 | max | total |
|---|---:|---:|---:|---:|---:|---:|
| `historical_value` | 0.00 | 30.00 | 80.00 | 100.00 | 750.00 | 6000.00 |
| `projected_future_value` | 0.00 | 78.54 | 360.00 | 360.00 | 9000.00 | 41774.50 |
| `clv_simple_total` | 0.00 | 168.54 | 390.00 | 390.00 | 9750.00 | 47774.50 |

35 New Customer (không booking) giữ `historical_value` và projection = 0 (không bị loại).

---

## 7. Giới hạn

- **Chưa có margin/cost:** đây là **revenue proxy**, không phải net-profit CLV.
- **Chưa có retention model:** multiplier theo recency là heuristic thô, **chưa** phải xác
  suất retention ước lượng từ dữ liệu.
- **Chưa backtest** theo doanh thu tương lai thật → **không được gọi là production CLV / forecast**.
- **Nhạy với cửa sổ quan sát ngắn:** khách có nhiều booking dồn trong thời gian ngắn (ví dụ
  VIP fixture đặt 5 booking trong ~10 ngày) cho `observation_months → 1` và `booking_rate`
  rất cao, khiến projection bị **thổi phồng**. Bản v1 chấp nhận giới hạn này; production cần
  cửa sổ quan sát/annualization ổn định hơn.
- **Fixture không phải production:** phân phối trên fixture mock chỉ để minh họa/kiểm thử.
- Mọi thay đổi công thức/horizon/multiplier/rounding phải **bump `formula_version`**.

---

## Tài liệu liên quan

- [Customer Feature Dataset Contract](../../../docs/sprint1/minh/feature_dataset_contract.md) — định nghĩa `total_revenue`, `avg_spending`, `booking_count`, các mốc booking.
- [Score Formula](score_formula.md) — R/F/M và scope RFM-only (`S2-DOC-03`); CLV dùng chung input nhưng **độc lập** với score.
- [Reconciliation Implementation Evidence](reconciliation_implementation.md) — cách sinh/chạy fixture snapshot (`S2-ANL-04`).
- [K-Means Experiment](kmeans_experiment.md) — bonus khám phá song song (`S2-ANL-05`).
