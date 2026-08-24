# S2-ANL-05 (Bonus) — Thử nghiệm K-Means Clustering vs Rule-based Segmentation

| Field | Value |
|---|---|
| **Task** | `S2-ANL-05` — So sánh K-Means Clustering với rule-based segmentation |
| **Owner** | Nguyễn Tuấn Minh |
| **Priority** | P2 (Bonus Challenge) |
| **Experiment version** | `s2-kmeans-v1` |
| **Phụ thuộc** | Sprint 2 DoD; `S2-DATA-01`, `S2-DATA-03`, Score Formula (`S2-DOC-03`), Rule Definition (`S2-DOC-02`) |
| **Trạng thái** | Experiment — không thay thế rule-based segmentation |

> ### Phạm vi
> Đây là **thử nghiệm khám phá (exploratory)**. K-Means **không** thay thế sáu segment
> rule-based, Score Formula, Customer Score Dataset, Insight API hay Dashboard. Module chỉ
> **đọc** artifact đã publish và **ghi output riêng** dưới `sprint2/kmeans/<run_id>`
> (runtime, không commit). Không sửa API contract, Dashboard, dataset chính thức hay công
> thức score.

---

## 1. Mục tiêu và ngoài phạm vi

**Mục tiêu:**
- Dùng K-Means để **khám phá pattern** khách hàng trên Customer Feature Dataset hợp lệ
  (unsupervised, không dùng nhãn segment).
- **So sánh** cluster tìm được với sáu segment rule-based hiện tại của cùng snapshot.
- Đưa ra kết luận business: nên **giữ** rule-based hay thay bằng K-Means; K-Means dùng để
  làm gì cho hợp lý.

**Ngoài phạm vi:**
- Không đưa K-Means vào vận hành, không thay quyết định segment/score.
- Không thay đổi API/Dashboard/contract/Score Formula/sáu segment chính thức.
- Không coi cluster là "đúng/sai" so với segment (K-Means không có ground-truth label).

---

## 2. Snapshot, input và chống leakage

**Snapshot / lineage.** Experiment chạy trên **đúng một snapshot**:
- `SOURCE_RUN_ID` (Sprint 1 Customer Feature Dataset) và `as_of_date` của snapshot đó;
- chỉ dùng customer **eligible** từ `S2-DATA-01` (pre-validation);
- so sánh cluster với segment lấy từ **đúng** Customer Score Dataset (`S2-DATA-03`) của
  `SCORE_DATASET_RUN_ID`.

Pipeline kiểm lineage trước khi chạy: pre-validation phải `COMPLETE` và thuộc
`source_run_id`; score dataset report phải `COMPLETE`, thuộc `source_run_id`, **và** có
`prevalidation_run_id` đúng bằng run dùng để lấy tập eligible. Vì vậy không thể cluster
eligibility của một lần pre-validation rồi so sánh với segment được tạo từ lần khác, dù cùng
`source_run_id`.

**Feature đầu vào (3 tín hiệu nguồn):**

| Feature model | Nguồn | Biến đổi |
|---|---|---|
| `has_booking` | suy ra từ `days_since_last_booking` | 1 nếu có booking hợp lệ (recency không null), 0 nếu không |
| `log_recency` | `days_since_last_booking` (impute null) | `log1p(recency)` |
| `log_frequency` | `booking_count` | `log1p(booking_count)` |
| `log_revenue` | `total_revenue` | `log1p(total_revenue)` |

**Chống leakage — tuyệt đối KHÔNG dùng làm feature đầu vào:** `customer_id`, PII,
`segment`, `rule_id`, `rule_version`, `customer_score`, và điểm R/F/M. `segment` chỉ được
dùng **sau khi cluster xong** để dựng bảng so sánh.

**Vì sao loại `avg_spending`:** `avg_spending ≈ total_revenue / booking_count`, tức là hàm
của revenue và frequency đã có. Đưa vào sẽ **trùng lặp tín hiệu** (multicollinearity) mà
không thêm chiều thông tin mới, nên loại để feature set gọn và dễ giải thích.

Unit test `test_segment_and_score_fields_never_affect_clustering` chứng minh: nhồi thêm
`segment`/`customer_score`/`rule_id`/`recency_score` vào feature row và đổi hẳn bảng segment
so sánh thì **cluster assignment không đổi** — các field đó không hề tham gia clustering.

---

## 3. Preprocessing

- **Revalidate input:** từ chối kiểu sai, `NaN`/`Infinity`, `total_revenue` âm/không parse
  được hoặc overflow khi đổi sang `float64`, `booking_count`/`days_since_last_booking` sai
  kiểu hoặc âm, và `customer_id` trùng. Không "âm thầm" tiêu thụ dữ liệu lỗi.
- **Decimal → numeric an toàn:** `total_revenue` (string/Decimal) được parse qua `Decimal`
  rồi mới đổi sang float, kiểm hữu hạn cả **trước và sau** khi đổi sang `float64`, và kiểm
  không âm. Vì thế Decimal hữu hạn nhưng quá lớn (ví dụ `1e9999` thành `inf` trong float64)
  cũng bị từ chối, không bị cap hoặc thay bằng 0.
- **Xử lý `days_since_last_booking = null`** (khách chưa có booking hợp lệ — trạng thái hợp
  lệ, không phải lỗi): **không loại khách**. Quy tắc tất định, ghi rõ:
  1. thêm indicator `has_booking = 0`;
  2. impute recency null về hằng số `NO_BOOKING_RECENCY_DAYS = 3650` ngày ("maximally
     stale") — indicator mang tín hiệu phân loại, hằng số chỉ đặt độ lớn.
- **Log transform:** `log1p` cho recency (đã impute), frequency và revenue để giảm lệch
  (skew) của phân phối tiền/số booking.
- **Scaling:** z-score theo từng feature (`StandardScaler` semantics) trước K-Means. Feature
  hằng số (std = 0) được đưa std về 1 để không chia cho 0 (đóng góp bằng 0).
- **Không** thay đổi Feature Dataset nguồn; mọi biến đổi chỉ trong bộ nhớ.

---

## 4. Dải K, metric và quy tắc chọn K

- **Dải K:** mặc định `K = 2..8`, tự lọc để **`K < số customer`**. `k_min` phải `>= 2`.
- **Cố định để tái lập:** `random_state = 42`, `n_init = 10` (chọn lần init có inertia nhỏ
  nhất), `max_iter = 300`, `tol = 1e-8`, feature list và preprocessing config; toàn bộ gắn
  với `experiment_version = s2-kmeans-v1`. Init bằng k-means++ rút từ một `RandomState` có
  seed cố định nên chạy lại cho **cùng kết quả**.
- **Metric ghi cho từng K:** `inertia`; `silhouette` (khi hợp lệ, ≥ 2 cluster); số lượng
  customer mỗi cluster; cluster nào **quá nhỏ** (dưới `SMALL_CLUSTER_FRACTION = 5%` × n).
  K nào hội tụ thành ít cluster không rỗng hơn giá trị yêu cầu bị loại khỏi report và lựa chọn.
- **Memory:** silhouette tính theo batch 128 customer, tránh cấp phát ma trận khoảng cách toàn
  bộ `n × n × feature`; thời gian tính vẫn tăng theo số cặp customer.
- **Chọn `recommended_k`:** silhouette cao nhất, **ưu tiên** nhóm K **không có cluster quá
  nhỏ** (tính diễn giải persona); khi hòa silhouette thì **ưu tiên K nhỏ hơn**. Nếu mọi K
  đều có cluster nhỏ thì chấp nhận đánh đổi và ghi rõ trong `recommended_reason`.
- **Canonical cluster label:** sau khi fit, gán lại `cluster_id 0..K-1` theo profile centroid
  **tất định**: revenue trung bình giảm dần → frequency giảm dần → recency tăng dần. Nhờ đó
  cùng input/config luôn cho cùng nhãn cluster (không phải index ngẫu nhiên của K-Means).
- **K=6** nằm trong dải mặc định và được ghi trong `metrics_per_k` nếu hội tụ đủ sáu cluster
  không rỗng để so sánh cạnh sáu segment; nếu `recommended_k != 6`, report thêm mục
  `comparison.k6`. **Không ép K=6** và **không** gọi so sánh này là "accuracy".

---

## 5. Cách chạy (CLI)

Cần extra `experiment` (chỉ thêm `numpy`; **không** cần scikit-learn):

```powershell
python -m pip install -e ".[experiment]"
```

Chạy experiment trên các run đã publish:

```powershell
python -m customer_intelligence.cli run-sprint2-kmeans-experiment `
  --source-run-id <SOURCE_RUN_ID> `
  --prevalidation-run-id <PREVALIDATION_RUN_ID> `
  --score-dataset-run-id <SCORE_DATASET_RUN_ID>
```

Tùy chọn `--k-min` / `--k-max` (mặc định `2` / `8`).

Để có snapshot demo đầy đủ sáu segment, sinh reconciliation fixture trước (xem
[Reconciliation Implementation Evidence](reconciliation_implementation.md)); console fixture
in `SOURCE_RUN_ID` và `SCORE_DATASET_RUN_ID`, còn `PREVALIDATION_RUN_ID` nằm trong
`score_dataset_result.json` (field `prevalidation_run_id`).

---

## 6. Output và cách đọc report

Output là **runtime artifact, không commit** (nằm dưới `data/output` / `data/reports` đã
`.gitignore`):

- `sprint2/kmeans/<run_id>/cluster_assignments.json` — mỗi customer eligible **đúng một**
  cluster:

  ```json
  {
    "customer_id": 1,
    "cluster_id": 0,
    "source_run_id": "...",
    "score_dataset_run_id": "...",
    "as_of_date": "2026-07-23",
    "experiment_version": "s2-kmeans-v1"
  }
  ```

- `sprint2/kmeans/<run_id>/kmeans_experiment_report.json` gồm:
  - `config` + `scaler` (mean/std) + `reproducibility_checksum`: bằng chứng tái lập;
  - `metrics_per_k`: inertia, silhouette, `cluster_sizes`, `small_clusters` cho từng K;
  - `recommended_k` và `recommended_reason`;
  - `comparison.recommended` (và `comparison.k6` nếu áp dụng): `cluster_profiles`
    (count, mean/median recency/booking/revenue, `share_with_booking`),
    `cluster_x_segment` (bảng chéo), `segment_share_within_cluster` (tỷ lệ segment trong
    mỗi cluster);
  - `warnings`: cảnh báo cluster nhỏ, silhouette yếu, và lưu ý K-Means không có nhãn
    business.

---

## 7. So sánh Cluster ↔ Rule-based Segment (trên reconciliation fixture)

Chạy trên fixture 100 customer (đủ sáu segment; `as_of_date = 2026-07-23`). **Đây là dữ liệu
mock để kiểm thử, không phải production** — input được thiết kế để mỗi customer rơi vào một
segment riêng, nên cluster tách rất "sạch"; dữ liệu thật sẽ nhiễu hơn nhiều.

**Metric theo K** (`recommended_k = 6`, silhouette 0.993, không cluster nào quá nhỏ):

| K | inertia | silhouette | cluster_sizes | cluster nhỏ |
|---:|---:|---:|---|---|
| 2 | 57.996 | 0.828 | 65, 35 | — |
| 3 | 28.955 | 0.795 | 35, 30, 35 | — |
| 4 | 6.473 | 0.887 | 5, 30, 30, 35 | — |
| 5 | 0.502 | 0.971 | 5, 15, 15, 30, 35 | — |
| **6** | **0.235** | **0.993** | 5, 10, 5, 15, 30, 35 | — |
| 7 | 0.000 | 1.000 | 2, 3, 10, 5, 15, 30, 35 | cluster 0, 1 |

> K=7 đạt silhouette 1.0 nhưng bắt đầu **tách vụn** (cluster 2 và 3 customer) nên bị loại khỏi
> khuyến nghị. K=8 hội tụ thành chỉ 7 cluster không rỗng trên fixture này, nên pipeline loại
> nghiệm suy biến thay vì báo sai là K=8.

**Bảng chéo `cluster_id × rule_based_segment` tại K=6:**

| cluster | Profile (revenue / freq / recency) | VIP | High Value | Potential | New Customer | Inactive | Churn Risk |
|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | rev 480 / f5 / r10 | **5** | 0 | 0 | 0 | 0 | 0 |
| 1 | rev 100 / f1 / r200 | 0 | 0 | 0 | 0 | 0 | **10** |
| 2 | rev 100 / f1 / r400 | 0 | 0 | 0 | 0 | **5** | 0 |
| 3 | rev 80 / f2 / r120 | 0 | **15** | 0 | 0 | 0 | 0 |
| 4 | rev 30 / f1 / r10 | 0 | 0 | **30** | 0 | 0 | 0 |
| 5 | rev 0 / f0 / r∅(3650) | 0 | 0 | 0 | **35** | 0 | 0 |

Trên fixture này, K=6 cho ánh xạ gần như **1:1** với sáu segment: K-Means tự tách được nhóm
VIP (revenue/frequency cao, recent), High Value, Potential (giao dịch thấp, recent),
New Customer (không booking), và tách Churn Risk vs Inactive theo recency. Điều này cho thấy
**các trục R/F/M mà rule-based dùng cũng chính là trục mà K-Means tự tìm ra** — nhưng đó là
vì fixture được dựng sạch, **không** phải bằng chứng K-Means tái tạo được segment trên dữ
liệu thật.

**Khác biệt cần lưu ý (kể cả khi tách sạch):**
- Ranh giới cluster là **liên tục theo khoảng cách**, không có ngưỡng nghiệp vụ cố định như
  rule (`181..365` cho Churn Risk, `rfm_sum >= 10` cho VIP…). Cùng một khách gần biên có thể
  đổi cluster khi dữ liệu đổi, trong khi rule cho kết quả ổn định và giải thích được.
- K-Means **không phân biệt precedence** (VIP vs Churn Risk khi cùng khớp) — nó chỉ gộp theo
  hình học, không có khái niệm "ưu tiên cảnh báo rời bỏ".
- Nhóm "không booking" bị chi phối bởi `has_booking`/recency impute; nhãn business (New
  Customer) vẫn phải do rule (profile age, `avg_spending`) quyết định, K-Means không tự biết.

---

## 8. Kết luận business

- **Giữ Rule-based làm segmentation chính.** Rule-based có **precedence rõ ràng**, **ngưỡng
  nghiệp vụ giải thích được** và **explanation truy vết được** tới từng khách — cần thiết cho
  voucher targeting, upsell, churn risk và VIP identification, và cho khả năng audit. K-Means
  không cung cấp những thứ đó: nó không có nhãn business sẵn, ranh giới không cố định, và
  không mã hóa được precedence.
- **K-Means chỉ là công cụ khám phá.** Giá trị của nó là: (1) **kiểm chứng** rằng các trục
  R/F/M mà rule dùng thực sự tách được nhóm khách; (2) gợi ý **persona** hoặc **tinh chỉnh
  ngưỡng** rule (ví dụ soi các cluster để calibrate threshold trên dữ liệu Team A thật);
  (3) phát hiện pattern chưa được rule bao phủ để đề xuất rule mới.
- **Không** dùng K-Means để tự thay API, Dashboard, Customer Score Dataset hay contract
  Sprint 2. Mọi thay đổi segment production vẫn phải qua Rule Definition được phê duyệt.

---

## 9. Giới hạn

- **Fixture không phải production:** 100 customer mock được thiết kế để rơi đúng segment, nên
  cluster tách sạch bất thường (silhouette ~0.99). Dữ liệu thật (phân phối lệch, biên mờ) sẽ
  cho silhouette thấp hơn và ánh xạ cluster↔segment **không** 1:1.
- **K-Means không có business label:** `cluster_id` chỉ là nhóm hình học đã canonical-hóa,
  không phải segment chính thức; việc gán ý nghĩa cho cluster vẫn cần con người/rule.
- **Nhạy với feature/scaling:** kết quả phụ thuộc lựa chọn feature, log-transform và cách
  impute recency; đây là các quyết định đã ghi trong `config`/`experiment_version`, đổi thì
  phải bump version.
- **Rule-based vẫn là quyết định chính** cho Sprint 2; K-Means là bonus khám phá, chưa
  calibrate trên dữ liệu production.

---

## Tài liệu liên quan

- [Score Formula](score_formula.md) — R/F/M và scope RFM-only (`S2-DOC-03`).
- [Segmentation Rule Definition](../vuong020304/segmentation_rule_definition.md) — sáu segment, precedence, threshold (`S2-DOC-02`).
- [Reconciliation Implementation Evidence](reconciliation_implementation.md) — cách sinh/chạy fixture snapshot (`S2-ANL-04`).
