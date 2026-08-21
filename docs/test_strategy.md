# Chiến lược kiểm thử Customer Intelligence Platform

Tài liệu này dành cho cả người ngoài nhóm: người review PR, người tiếp nhận bàn giao, hoặc
người chỉ cần biết chạy lệnh nào trước khi demo. Nó mô tả cách bộ test được tổ chức, chứ
không lặp lại nội dung của từng test.

## 1. Một bộ test, bốn cách chọn

Toàn bộ test nằm trong một thư mục `tests/` duy nhất và **chạy hoàn toàn offline**. Không
có test nào gọi API thật của Team A hay Team C. Các "suite" dưới đây **không phải** bốn cây
test riêng biệt; chúng là bốn cách chọn (`-m`) trên cùng một tập hợp đó.

| Suite | Lệnh | Nội dung | Khi nào chạy |
|---|---|---|---|
| Smoke | `pytest -m smoke -q` | Mỗi chặng Sprint 1 → Sprint 2 → Sprint 3 → API → Dashboard có một test đại diện, cộng một lần chạy liên tục qua cả năm chặng | Mỗi commit, và trước khi demo |
| Data Quality & Core Logic | `pytest -m core_dq -q` | Metric, RFM, segment, rule gợi ý, nullability, quarantine, checksum, lineage | Khi sửa business logic hoặc data logic |
| Integration & API | `pytest -m integration_api -q` | Pipeline trên fixture, repository, API qua `TestClient`, wiring Dashboard, contract và OpenAPI | Trước khi mở PR hoặc merge |
| Regression | `pytest -q` | **Toàn bộ** test offline | Trước release hoặc trước một commit quan trọng |

Số liệu tại thời điểm viết (2026-08-21): tổng 1028 test — smoke 11, `core_dq` 657,
`integration_api` 538, và 112 test không mang marker nào.

**Regression không có marker riêng.** Đây là điểm dễ hiểu nhầm nhất: `pytest -q` là tập
toàn bộ, không phải một tập thứ tư song song với ba tập kia. Một test không mang marker nào
vẫn luôn chạy trong regression. Vì vậy không bao giờ được đánh giá độ phủ bằng cách cộng ba
suite lại.

## 2. Nguyên tắc gắn marker

Marker được khai báo trong `pyproject.toml` và gắn **theo hành vi thật của test**, không
theo tên thư mục. Một test unit kiểm wiring cấu hình vẫn là `integration_api`; một test nằm
trong `tests/integration/` mà nội dung là quarantine và lineage thì mang cả `core_dq`.

- Một test được phép mang nhiều marker. Các module pipeline chạy trên fixture vừa chứng
  minh wiring vừa khẳng định tính đúng của dữ liệu, nên mang cả hai.
- Marker đặt ở cấp module (`pytestmark`) khi cả module cùng một loại hành vi, và đặt ở từng
  test khi module trộn hai loại. `tests/unit/test_team_a_client.py` là ví dụ: phần parse và
  quarantine là `core_dq`, phần dựng URL request là `integration_api`.
- Mỗi module mang marker đều có một dòng chú thích ngay trên `pytestmark` nêu lý do, để lần
  sửa sau không phải đoán.

**Các module cố ý không mang marker:** những thử nghiệm bonus (K-Means, CLV, rule engine
thử nghiệm của Sprint 2) không thuộc bề mặt bàn giao v1.0, nên không nằm trong suite có tên
nào. Chúng vẫn chạy đầy đủ trong regression.

`--strict-markers` được bật sẵn trong `addopts`. Nó chặn **marker chưa khai báo được gắn
trong source**: viết `@pytest.mark.core_dqq` trong file test sẽ làm pytest báo lỗi
`'core_dqq' not found in markers configuration option` ngay khi collect.

**Nó không kiểm biểu thức `-m`.** Gõ sai tên suite trên dòng lệnh, ví dụ
`pytest -m core_dqq -q`, không hề báo lỗi: pytest deselect toàn bộ test và thoát với exit
code `5`. Vì vậy luôn đọc dòng tổng kết — `11 passed, 1017 deselected` là chạy đúng, còn
`1028 deselected` mà không có test nào passed nghĩa là tên suite sai, không phải là suite
rỗng. Ba tên hợp lệ chỉ có `smoke`, `core_dq`, `integration_api`.

## 3. Phạm vi Smoke suite

Smoke phải mỏng. Nó gồm hai phần: một test đại diện cho mỗi chặng, và một test chạy liên
tục qua cả năm chặng.

Tám test đại diện dưới đây **độc lập với nhau** — mỗi test tự dựng fixture và run riêng,
không nhận snapshot từ test đứng trước. Chúng trả lời câu hỏi "từng chặng còn chạy không",
không phải "một snapshot đi hết được từ đầu tới cuối".

| Chặng | Test đại diện |
|---|---|
| Sprint 1 — ingestion và snapshot | `tests/integration/test_sprint1_pipeline.py::test_sprint1_pipeline_acceptance_e2e` |
| Sprint 2 — pre-validation | `tests/integration/test_sprint2_prevalidation.py::test_prevalidation_marks_clean_feature_dataset_fully_eligible` |
| Sprint 2 — scoring | `tests/integration/test_sprint2_scoring.py::test_scoring_scores_every_eligible_row_from_clean_dataset` |
| Sprint 2 — segmentation | `tests/integration/test_sprint2_segmentation.py::test_segmentation_runs_for_all_clean_eligible_rows` |
| Sprint 2 — Score Dataset | `tests/integration/test_sprint2_score_dataset.py::test_score_dataset_publishes_joined_rows_with_final_run_id` |
| Sprint 3 — Recommendation Dataset | `tests/integration/test_sprint3_recommendations.py::test_pipeline_publishes_dataset_and_report_with_lineage` |
| API — response thành công | `tests/api/test_v1_customer_intelligence.py::test_every_route_returns_the_canonical_envelope` |
| Dashboard — trạng thái READY | `tests/integration/test_sprint3_dashboard.py::test_ready_snapshot_exposes_recommendation_metadata_and_rows` |

Câu hỏi đầu-cuối do một test riêng trả lời:
`tests/integration/test_sprint3_dashboard.py::test_dashboard_dataset_and_api_v1_agree_on_the_representative_fixture`.
Fixture `workspace` của nó chạy Sprint 1 → Sprint 2 → Sprint 3 trên **một** workspace, rồi
test đối chiếu Dashboard repository với API `/v1` trên đúng snapshot đó. Đây là lần chạy
liên tục duy nhất trong smoke.

Thêm test vào smoke chỉ khi nó bảo vệ một chặng **chưa** có đại diện. Smoke không phải nơi
chứng minh edge case; edge case thuộc `core_dq`.

## 4. Ranh giới giữa fixture, mock và lần chạy trên môi trường thật

| Loại | Chạy ở đâu | Nói được điều gì |
|---|---|---|
| Fixture và mock transport | Trong pytest, offline | Logic và wiring của Team B đúng theo contract đã thống nhất |
| Ingestion chạy trên môi trường thật | **Ngoài pytest**, chạy tay khi cần | Môi trường Team A tại một thời điểm cụ thể trả về cái gì |

**Chưa có lệnh probe riêng.** Hiện tại cách duy nhất để chạm dữ liệu Team A thật là đặt
`TEAM_A_BASE_URL` trỏ vào môi trường thật rồi chạy lệnh ingestion bình thường:

```powershell
customer-intelligence run-sprint1 --as-of-date YYYY-MM-DD
```

`--as-of-date` là mốc tính mọi metric của lần chạy. Điền ngày thật của lần chạy đó và
**không đặt ngày ở tương lai** theo giờ UTC+07 — đây là múi giờ pipeline dùng làm mốc cắt
transaction, nên một ngày tương lai sẽ gộp cả những giao dịch chưa tới hạn vào snapshot và
tạo ra recency sai. Hiện `run-sprint1` **chưa** chặn việc này; cho tới khi guard được thêm
thì người chạy phải tự kiểm.

Lệnh này **opt-in**, chỉ chạy khi có người tự cấu hình và tự gọi. Về phía Team A nó **chỉ
gửi request `GET`** và không ghi gì lên hệ thống của họ. Nhưng nó **không phải read-only ở
phía Team B**: nó ghi raw snapshot vào `RAW_SNAPSHOT_DIR`, dataset vào `OUTPUT_DIR` và
report vào `REPORT_DIR`, đúng như một lần chạy pipeline thật. Vì vậy đừng gọi nó là "probe
thuần đọc". Muốn giữ artifact thật tách khỏi lần chạy thăm dò thì trỏ ba biến đó vào một
thư mục riêng trước khi chạy.

Một lệnh probe chỉ đọc và không ghi artifact vẫn **chưa được triển khai**; nếu cần thì đó
là một task riêng.

Quy tắc bắt buộc:

- **Không đưa live API vào bộ test.** Test phải cho cùng kết quả trên máy không có mạng.
- **Không xóa fixture hay mock để thay bằng live.** Fixture kiểm định logic; lần chạy trên
  môi trường thật kiểm định môi trường. Chúng trả lời hai câu hỏi khác nhau và không thay
  thế nhau được.
- Kết quả một lần chạy như vậy là ảnh chụp của một thời điểm, không phải bằng chứng hồi
  quy. Nó không được dùng làm căn cứ để nới lỏng một test offline.

## 5. Quy tắc de-duplication

Một test chỉ được xóa hoặc gộp khi chứng minh được **cả hai** điều sau:

1. Assertion hoặc hành vi mà nó bảo vệ đã được một test khác bảo vệ đầy đủ; và
2. Test giữ lại nằm ở tầng phù hợp hơn, hoặc có độ phủ mạnh hơn.

Không xóa test bảo vệ contract, chất lượng dữ liệu, metric, lineage, response công khai của
API, ranh giới PII, quarantine, checksum, hay bất kỳ edge case nào có thể tạo ra dữ liệu
sai. Khi nghi ngờ thì giữ lại.

Thu hẹp parameterization chỉ khi các input thật sự tương đương về **nghĩa**. Nếu một cách
viết input đã được chứng minh quy về cùng giá trị ở tầng thấp hơn, thì lặp lại nó ở tầng
cao hơn là kiểm lại tầng thấp, không phải kiểm thêm hành vi mới — trường hợp này thu hẹp
được, và phải ghi lý do ngay tại chỗ.

Trùng tên test giữa hai module **không** đồng nghĩa với trùng nội dung. Ví dụ
`test_dashboard_top_customers.py` và `test_dashboard_top_customers_wiring.py` có tên gần
nhau nhưng một bên kiểm quy tắc xếp hạng trên dữ liệu dựng tay, bên kia kiểm rằng repository
thật sự cấp được dữ liệu đó từ artifact đã publish. Cả hai đều cần.

## 6. Trước khi mở PR

```powershell
pytest -m integration_api -q
pytest -q
```

Nếu thay đổi chạm business logic hoặc data logic thì chạy thêm `pytest -m core_dq -q`
trong lúc làm. Lý do là **phạm vi**, không phải tốc độ: nó chỉ chạy phần liên quan tới đúng
thứ anh đang sửa nên kết quả đọc nhanh hơn. Đừng chọn nó để tiết kiệm thời gian — đo trên
máy dev, `core_dq` mất xấp xỉ bằng regression, vì phần lớn thời gian nằm ở các pipeline
integration mà cả hai đều chạy.
