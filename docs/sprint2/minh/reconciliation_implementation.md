# S2-ANL-04 Reconciliation - Implementation Evidence

Tài liệu bàn giao và bằng chứng cho task **S2-ANL-04 (Đối soát KPI/API/Dashboard với Customer Score Dataset)**. Phụ thuộc: `S2-ANL-02` (Customer Insight API) và `S2-ANL-03` (Dashboard), cùng đọc một snapshot.

## 1. Mục tiêu và phạm vi

Cung cấp **bằng chứng tự động, tái lập được** rằng với **cùng một snapshot**, ba nguồn cho dữ liệu nhất quán:

- **Customer Score Dataset** (S2-DATA-03) - nguồn sự thật.
- **Customer Insight API** (S2-ANL-02) - gọi thật qua bốn endpoint Sprint 2 không gắn phiên bản (unversioned) (`/customer/{id}/profile|segment|score`, `/segments`); không dùng contract Sprint 3 `/v1/...`.
- **Dashboard** (S2-ANL-03) - qua `DashboardRepository` + `build_aggregations()`.

Không sửa Business Rule segmentation, Score Formula RFM-only, logic validation, API contract, Dashboard UI hay `dashboard.py` mẫu. Reconciliation **không** tính lại score/segment; mọi expected được tính từ dataset/pipeline/API đang chạy, không hard-code KPI/revenue/score.

## 2. Kiến trúc và file

| Thành phần | Vai trò |
|---|---|
| [src/customer_intelligence/reconciliation/report.py](../../../src/customer_intelligence/reconciliation/report.py) | Logic đối soát: `reconcile(repository, api, source)` load một snapshot, dựng lại ba phần Dashboard bằng `build_aggregations()` (không copy công thức), chạy 6 check so với dataset, API và catalog. Trả `ReconciliationReport` có cấu trúc (per-check pass/fail, expected, actual, differences). Streamlit-free và **không** import FastAPI/test client - API truyền qua `ApiProbe`, profile/feature nguồn (cùng `source_run_id`) truyền qua `SourceProbe`; danh mục `/segments` đối chiếu `SEGMENT_CATALOG` hiện có. Expected luôn lấy từ artifact nguồn, không hard-code. |
| [src/customer_intelligence/reconciliation/source.py](../../../src/customer_intelligence/reconciliation/source.py) | `FileSourceProbe` runtime: đọc Customer Profile/Feature Dataset của `source_run_id` từ đĩa + suy ra feature availability qua pre-validation. Streamlit/FastAPI-free; dùng chung cho runner và test. |
| [src/customer_intelligence/reconciliation/runner.py](../../../src/customer_intelligence/reconciliation/runner.py) | Runner runtime + CLI: đọc manifest fixture, trỏ API thật (FastAPI `TestClient`), `DashboardRepository`, `FileSourceProbe` vào cùng snapshot, chạy `reconcile()`, ghi `reconciliation_report.json`. FastAPI/TestClient **chỉ** ở đây. |
| [src/customer_intelligence/reconciliation/fixture.py](../../../src/customer_intelligence/reconciliation/fixture.py) | Fixture builder + CLI runtime tất định: danh sách tĩnh 15 hotel, sinh raw Team A, chạy pipeline thật Sprint 1 -> Sprint 2, ghi artifact + manifest, validate. Mock acceptance-only. |
| [tests/integration/test_sprint2_reconciliation.py](../../../tests/integration/test_sprint2_reconciliation.py) | Test integration: import fixture builder/`FileSourceProbe`/runner từ module `src`, gọi API thật qua `TestClient`; các nhóm assertion + test âm + test CLI generator + test runner. |

Tách bạch: fixture builder/CLI + source probe + runner (module `src` runtime) / reconciliation logic (src, FastAPI-free) / test. Dashboard và API **không** phụ thuộc vào code test-only; test **không** giữ bản sao fixture builder/source probe.

## 3. Cách fixture được tạo

Fixture đi qua **đúng luồng pipeline hợp lệ**, không ghi thẳng segment/score:

```text
raw Team A (customers, hotels, bookings, transactions)
  -> run_sprint1 (identity + Customer Feature Dataset)  => source_run_id, data_quality_report
  -> run_sprint2_prevalidation (S2-DATA-01)
  -> run_sprint2_scoring (S2-DATA-02, RFM-only)
  -> run_sprint2_segmentation (S2-C360-03)
  -> run_sprint2_score_dataset (S2-DATA-03)             => final_run_id, dataset + report (checksum, lineage)
```

Nhờ đó fixture có `run_id`, `source_run_id`, `dataset_checksum`, `as_of_date` (`2026-07-23`), `data_version` (`sprint1`) và report hợp lệ - đúng những gì Dashboard/API kiểm tra. Input (ngày booking, số tiền, `created_at`) được thiết kế để **rule thật** đặt mỗi customer vào đúng segment; nếu một phân bố không ra đúng segment thì chỉnh input, không chỉnh rule.

### 3.1. Quy mô và phân bố (100 / 100 / 15 / 100)

| Segment | Customer | Booking | Thiết kế input để rơi đúng segment |
|---|---:|---:|---|
| VIP | 5 | 25 | 5 booking completed/khách, recency 10 ngày, revenue cao (M4/M5, freq>=5, RFM>=10) |
| High Value | 15 | 30 | 2 booking/khách, recency 120 ngày, revenue trung bình (RFM 7..9, M>=3, chưa đạt VIP) |
| Potential | 30 | 30 | 1 booking/khách, recency 10 ngày, revenue thấp (M=2) -> fallback |
| New Customer | 35 | 0 | Không booking/transaction; profile tạo 10 ngày trước as_of (age 0..30), `avg_spending=null` |
| Churn Risk | 10 | 10 | 1 booking/khách, recency 200 ngày (181..365) |
| Inactive | 5 | 5 | 1 booking/khách, recency 400 ngày (>365) |
| **Tổng** | **100** | **100** | 100 transaction `paid`/`USD`, ánh xạ 1-1 với 100 booking |

New Customer không có booking hay paid transaction hợp lệ. 100 booking được phân bổ trên cả 15 hotel (mỗi hotel >=1 booking; test xác nhận). Có customer lặp lại hotel (VIP đặt 3 lần cùng một hotel) để `favorite_hotel_id` được kiểm chứng.

### 3.2. Nguồn dữ liệu hotel: danh sách tĩnh trong fixture

Fixture chứa danh sách **tĩnh** 15 hotel trong [src/customer_intelligence/reconciliation/fixture.py](../../../src/customer_intelligence/reconciliation/fixture.py) (`_HOTEL_REFERENCE` / `_reference_hotels()`); **không phụ thuộc file Markdown runtime**. `name`/`address`/`city` giữ nguyên tiếng Việt Unicode, thứ tự 1-15 (`hotel_id` 1..15).

| Field Hotel | Nguồn |
|---|---|
| `hotel_id` | Số thứ tự 1..15 (theo danh sách tham chiếu tĩnh) |
| `name` | Dữ liệu tham chiếu tĩnh, giữ nguyên văn |
| `address` | Dữ liệu tham chiếu tĩnh, giữ nguyên văn (đầy đủ) |
| `city` | Khu vực trong danh sách tham chiếu (ví dụ "Phú Quốc", "Nha Trang", ...) |
| `country` | Metadata fixture kỹ thuật, đặt cố định `"Vietnam"` |
| `star_rating`, `description`, `created_at`, `updated_at` | **Metadata fixture kỹ thuật, tất định, KHÔNG phải dữ liệu thực tế** (contract Hotel bắt buộc nhưng danh sách tham chiếu không có). `star_rating=3`, `description` ghi rõ là placeholder. |

Giới hạn: `country`/`star_rating`/`description`/`created_at`/`updated_at` không phản ánh thông tin hotel thật; chỉ để hợp lệ contract. Danh sách này **chỉ** áp dụng cho fixture reconciliation, **không** thay mock hotel baseline của project.

### 3.3. Edge case tùy chọn: pending booking kèm paid transaction

Ngoài 100 customer của phân bố trên, generator có thêm **một** customer edge case **tùy chọn** (`build_reconciliation_fixture(..., include_pending_paid_customer=True)`; mặc định tắt):

| Bản ghi | Giá trị | Ý nghĩa |
|---|---|---|
| Customer | `customer_id = 101` (`PENDING_PAID_CUSTOMER_ID`) | Hồ sơ synthetic sinh bằng cùng helper như 100 customer kia; email/phone/tên đều là giá trị kỹ thuật (`customer101@fixture.internal`) |
| Booking | `id = 101`, `status = "pending"`, `total_amount = "250.00"` | Booking nằm trong snapshot (`booking_date` = `as_of_date` - 5 ngày), bị loại khỏi Booking Count Scope **chỉ vì trạng thái** |
| Transaction | `id = 101`, `status = "paid"`, `amount = "100.00"`, `created_at` = ngày booking | Nằm trước `as_of_date`, thuộc Paid Transaction Scope |

Hai số tiền **cố ý khác nhau**: nếu revenue được lấy từ `Booking.total_amount` thay vì từ Transaction, assertion sẽ ra `250.00` và test đỏ.

**Mục đích.** Khóa cách hiểu metric hiện hành của Team B bằng output thật của pipeline, không phải bằng lời gọi helper rời rạc. Trên artifact xuất bản của lần chạy này, dòng Feature Dataset của customer 101 là:

| Metric | Giá trị | Cơ sở |
|---|---|---|
| `total_revenue` | `100.00` | Doanh thu lấy từ Transaction `paid`, không từ Booking |
| `booking_count` | `0` | Booking `pending` không thuộc Booking Count Scope (`confirmed`/`completed`) |
| `avg_spending` | `100.00` | Mẫu số là số booking có payment thành công, không phải số booking trong Booking Count Scope |

Customer 101 **không** bị quarantine ở bất kỳ chặng nào: Sprint 1 (booking `pending` không phải Data Quality Issue, chỉ `cancelled` mới loại Transaction), pre-validation S2-DATA-01, Customer Score Dataset và Recommendation Dataset đều giữ nó. Rule thật xếp nó vào **Potential** (không có booking hợp lệ, profile quá cũ so với cửa sổ New Customer), nên nó nhập vào một segment sẵn có chứ không sinh segment mới.

**Vì sao để tùy chọn.** Bật mặc định sẽ đổi mọi con số acceptance đã ghi trong tài liệu Sprint 2 (100 customer, phân bố 5/15/30/35/10/5, manifest, mock Team A HTTP, và cả kết quả bonus K-Means/CLV). Để tùy chọn thì workspace acceptance và mọi consumer hiện có giữ nguyên đúng bộ 100 customer đang được tài liệu hóa; chỉ test coverage bật cờ này. Khi bật: 101 customer / 101 booking / 101 transaction, phân bố Potential 31, vẫn **đủ sáu segment, năm recommendation rule và `SYSTEM_FALLBACK`**.

Kiểm chứng: [tests/integration/test_fixture_coverage.py](../../../tests/integration/test_fixture_coverage.py) chạy Sprint 1 -> Sprint 2 -> Sprint 3 thật trên fixture có bật cờ, đọc ba metric từ artifact đã xuất bản, và assert coverage sáu segment / năm rule / fallback không suy giảm.

**Phạm vi.** Fixture khóa contract Team B **đang áp dụng**: `total_revenue` lấy từ Transaction `paid`, mẫu số `avg_spending` là số booking có payment thành công. Đây là định nghĩa đã chốt và đang chạy trong pipeline, không phải một phương án đang treo. Chuyển sang định nghĩa của Team A (`Booking.total_amount`) là **thay đổi contract**: cần quyết định tường minh, rồi cập nhật đồng bộ tài liệu metric, feature contract, pipeline, API, Dashboard, fixture và test - không phải sửa riêng test này cho xanh. Fixture cũng **không** thay thế seed live: nó chỉ bảo đảm độ phủ tất định, offline, để chạy test khi chưa có (hoặc không nên gọi) nguồn thật.

## 4. Sinh fixture runtime (mock, không commit)

### 4.1. Demo qua Team A Mock HTTP

Khi Team A chưa deploy, chạy mock HTTP cục bộ để Sprint 1 gọi qua
`TeamAClient` bằng HTTP thật. Mock chỉ phục vụ bốn endpoint đọc mà Sprint 1 sử
dụng, với 100 customer fixture có đủ sáu segment; không phải Team A production.

Ở terminal thứ nhất:

```powershell
uvicorn customer_intelligence.reconciliation.team_a_mock:app --host 127.0.0.1 --port 8001
```

Ở terminal thứ hai, sinh workspace demo từ mock HTTP và đối soát ngay:

```powershell
python -m customer_intelligence.reconciliation.fixture --workspace-dir data/sprint2_demo --team-a-base-url http://127.0.0.1:8001/api/v1
python -m customer_intelligence.reconciliation.runner --workspace-dir data/sprint2_demo
```

Console fixture in `SOURCE_RUN_ID` và `SCORE_DATASET_RUN_ID`. Dùng hai giá trị
đó cùng các đường dẫn sau khi chạy Insight API/Dashboard:

```dotenv
OUTPUT_DIR=data/sprint2_demo/output
REPORT_DIR=data/sprint2_demo/reports
SOURCE_RUN_ID=<SOURCE_RUN_ID in từ fixture>
SCORE_DATASET_RUN_ID=<SCORE_DATASET_RUN_ID in từ fixture>
```

Manifest ghi `source_mode="http"` và `team_a_base_url` để phân biệt lần chạy
này với mock transport nội bộ. Khi Team A deploy, thay giá trị
`--team-a-base-url`; không đổi pipeline hay contract.

### 4.2. Sinh fixture in-process

Sinh dữ liệu mock runtime (100 customer / 100 booking / 15 hotel tĩnh / 100 paid USD transaction) và chạy pipeline thật Sprint 1 -> Sprint 2 để có artifact JSON trên đĩa, **trước** khi cấu hình API/Dashboard hay chạy reconciliation:

```powershell
python -m customer_intelligence.reconciliation.fixture --workspace-dir data/reconciliation_fixture
```

Lệnh không có `--team-a-base-url` giữ `httpx.MockTransport` in-process để test
chạy nhanh. Tham số CLI:

- `--workspace-dir` (mặc định `data/reconciliation_fixture`): thư mục chứa artifact.
- `--as-of-date` (mặc định `2026-07-23`): as_of_date của snapshot. **Được hỗ trợ thực sự với mọi ngày hợp lệ** - toàn bộ timestamp fixture (created_at/updated_at của hotel/booking/transaction, ngày booking theo recency, created_at của New Customer đúng 10 ngày trước, của khách khác đủ xa trước ngày) đều được suy ra từ ngày này; transaction created_at luôn nằm trước cutoff snapshot của đúng as_of_date. Không còn hard-code `2026-07-23` trong dữ liệu.
- `--team-a-base-url`: gọi Team A-compatible HTTP API này qua `TeamAClient`; khi được truyền, không fallback sang `MockTransport`.
- `--clean`: xóa workspace trước khi sinh lại. **Không** có `--clean` mà workspace đã có manifest thì command báo lỗi và exit code khác 0, **không** ghi đè im lặng (mỗi lần chạy tạo run id mới, không đụng run cũ). `--clean` phải qua **hai guard** trước khi xóa:
  1. **Vị trí:** workspace phải là thư mục con của project root hoặc system temp; từ chối (raise, không xóa gì) nếu target là project root, `.` khi cwd là project root, system temp root, drive/filesystem root, hoặc path ngoài hai root - kiểm bằng `Path.resolve()`/`relative_to()`, không string-prefix.
  2. **Nhận diện fixture (validate schema/kiểu):** vị trí hợp lệ **chưa đủ** (thư mục thường như `data/output` cũng nằm trong project). `--clean` chỉ xóa khi workspace có `reconciliation_fixture_manifest.json` **qua validation schema tối thiểu nhưng tường minh**: `fixture_marker` đúng `s2-anl-04-reconciliation-fixture`; `manifest_version` là `int` bằng version hiện tại; `source_run_id`/`score_dataset_run_id` là chuỗi không rỗng; `as_of_date` là ISO date parse được; `counts` là dict đúng key `customers/bookings/hotels/transactions` với value `int` dương khớp fixture cố định; `segment_distribution` là dict không rỗng, key chuỗi không rỗng, value `int` dương khớp `EXPECTED_DISTRIBUTION`. Thiếu manifest, JSON hỏng, hoặc **bất kỳ field rỗng/sai kiểu/sai version** -> raise `FixtureError` ("Refusing to --clean non-fixture workspace"), **không** xóa file nào.

Cấu trúc file output trong workspace:

```text
data/reconciliation_fixture/
  raw/<SOURCE_RUN_ID>/            customers|hotels|bookings|transactions.json, manifest.json
  output/<SOURCE_RUN_ID>/         customer_dataset.json, customer_feature_dataset.json
  output/sprint2/<SCORE_RUN_ID>/  customer_score_dataset.json
  reports/<SOURCE_RUN_ID>/        data_quality_report.json
  reports/sprint2/<SCORE_RUN_ID>/ score_dataset_result.json (checksum, lineage)
  reconciliation_fixture_manifest.json
```

Đây là **mock runtime data, không phải production và không commit** (`.gitignore` đã bỏ qua `data/reconciliation_fixture/`). Sau khi sinh, command validate ngay: đúng 100 score rows, đúng phân bố sáu segment, report `COMPLETE` + checksum/lineage hợp lệ, đủ 15 hotel + 100 booking/100 transaction; sai thì exit code khác 0 kèm lỗi có ngữ cảnh.

Console và `reconciliation_fixture_manifest.json` in ra thông tin dễ copy để bước sau cấu hình:

- `SOURCE_RUN_ID`, `SCORE_DATASET_RUN_ID`;
- `OUTPUT_DIR` = `<workspace>/output`, `REPORT_DIR` = `<workspace>/reports`, `raw_dir`;
- đường dẫn Customer Feature Dataset, Customer Score Dataset, Score Dataset Result report.

Dùng chúng để cấu hình API/Dashboard (`.env`): `SOURCE_RUN_ID`, `SCORE_DATASET_RUN_ID`, `OUTPUT_DIR`, `REPORT_DIR`; rồi chạy API (`uvicorn ...`) / Dashboard (`streamlit run ...`) trên cùng snapshot.

### 4.1. Chạy đối soát (runner) và ghi evidence JSON

Sau khi sinh fixture, chạy runner trên chính workspace đó để đối soát Dataset ↔ API ↔ Dashboard và lưu report:

```powershell
python -m customer_intelligence.reconciliation.runner --workspace-dir data/reconciliation_fixture
```

Runner đọc `reconciliation_fixture_manifest.json`, lấy `source_run_id`/`score_dataset_run_id` và suy ra thư mục `output`/`reports` theo cấu trúc cố định của workspace fixture, trỏ API thật (FastAPI `TestClient` - gọi toàn bộ route/API stack, **không cần uvicorn**), `DashboardRepository` và `FileSourceProbe` vào cùng snapshot, chạy `reconcile()`, rồi ghi:

```text
<workspace>/reports/sprint2/<SCORE_DATASET_RUN_ID>/reconciliation_report.json
```

Console in run IDs, đường dẫn report và trạng thái PASS/FAIL. Exit code `0` khi PASS; `1` khi report FAIL; `2` khi manifest/artifact không hợp lệ hoặc lỗi runtime. Khi **source artifact hỏng** (`customer_dataset.json`/`customer_feature_dataset.json` không đọc/parse/pre-validation được), runner in một dòng bắt đầu bằng `ERROR:`, return exit `2` và **không** ghi `reconciliation_report.json` (đối soát chưa chạy). `reconciliation_report.json` là artifact runtime, **không commit** (nằm trong `data/reconciliation_fixture/` đã ignore).

## 5. Lệnh chạy test

Test integration tự sinh fixture trên `tmp_path` (không dùng workspace ở trên, không cần API server/Streamlit):

```powershell
python -m pytest tests/integration/test_sprint2_reconciliation.py -q
```

Fixture builder dùng chung ở module runtime `customer_intelligence.reconciliation.fixture`; test import từ đó, không giữ bản sao trong `tests/`.

## 6. Quy tắc so sánh / làm tròn

- **Count / distribution:** so sánh số nguyên tuyệt đối. Tỷ lệ % = `count/total*100`, so sánh các giá trị số thực với sai số cho phép `PCT_TOLERANCE = 1e-9`; tổng tỷ lệ phần trăm phải xấp xỉ 100% trong cùng sai số cho phép.
- **Revenue:** dùng `Decimal` cho mọi phép cộng và so sánh (khớp tuyệt đối, không sai số). Chỉ làm tròn ở tầng hiển thị (Dashboard/`format_money`), **không** làm tròn trong đối soát nên không che chênh lệch tính toán.
- **API vs dataset:** so sánh bằng nhau từng trường (field) trên payload envelope Sprint 2.
- **Metadata:** phân biệt theo endpoint - `/profile` dùng `meta.run_id == source_run_id` (Sprint 1), còn `/segment` và `/score` dùng `meta.run_id == score_dataset_run_id`; `as_of_date`/`data_version` khớp artifact tương ứng; `source_run_id` phải tồn tại và nhất quán (lineage).

## 7. Các kiểm tra đối soát

`reconcile()` chạy 6 check và trả `ReconciliationReport`:

1. `segment_distribution_vs_dataset` - đủ 6 segment; count và % khớp dataset; tổng = số dòng valid; tổng % ~ 100.
2. `revenue_distribution_vs_source` - revenue từng segment và grand total = tổng `total_revenue` Sprint 1 (Decimal).
3. `vip_list_vs_dataset` - đúng và chỉ customer VIP; thứ tự `customer_score` giảm dần rồi `customer_id` tăng dần; không lộ PII.
4. `api_vs_dataset` - **bắt buộc có customer đại diện của đủ sáu segment chính thức** (thiếu segment, hoặc có segment lạ/ngoài enum, thì check `passed=False` **kể cả khi** các endpoint còn lại khớp - ghi `Difference("representatives.segment_coverage", ...)`). Với mỗi đại diện:
   - `/segment` và `/score`: mọi trường khớp dataset row;
   - `/profile`: **toàn bộ** `data.profile` (`customer_id`, `name`, `gender`, `nationality`, `created_at`, `updated_at`) khớp Customer Profile nguồn; `feature_availability` khớp trạng thái pre-validation; khi `AVAILABLE`, **toàn bộ** `data.features` (`booking_count`, `total_revenue`, `avg_spending`, `last_booking_date`, `days_since_last_booking`, `favorite_hotel_id`, `favorite_location`) khớp Customer Feature Dataset nguồn; khi không available, `features` phải là `null` (không coi `null`/`0` là dữ liệu hợp lệ); không lộ PII.
5. `segments_catalog_vs_contract` - gọi `GET /segments`: kiểm HTTP 200 + đúng envelope; danh mục trả về đúng sáu segment chính thức (không thiếu, không trùng, không dư); mỗi mục khớp catalog hiện có (`SEGMENT_CATALOG`: `precedence_rank`, `is_fallback`, `business_role`) - không tạo business rule mới; metadata `segment_catalog_version`, cùng `as_of_date`/`data_version` lấy từ source snapshot theo semantics của endpoint. Sai status/payload/coverage/metadata đều tạo `Difference` dễ debug.
6. `metadata_consistency` - kiểm cả ba endpoint customer cho từng đại diện, đúng semantics run_id theo endpoint (profile -> source run; segment/score -> score dataset run); `as_of_date`/`data_version` khớp artifact tương ứng; dataset rows / Dashboard snapshot / lineage nhất quán. Mismatch ghi `Difference` theo từng endpoint + customer (ví dụ `profile.meta.run_id`).

Test integration bao phủ: (1) pipeline + dataset/lineage/checksum + **Counter phân bố chính xác** (VIP 5, High Value 15, Potential 30, New Customer 35, Churn Risk 10, Inactive 5) + 100 booking/100 transaction, (2) 15 hotel đúng ID/tên/địa chỉ + coverage + favorite_hotel, (3) API vs dataset mỗi segment (gồm spot-check profile/features đầy đủ), (4) segment distribution, (5) revenue distribution (Decimal), (6) VIP list, (7) metadata theo endpoint, (8) **test âm** (segment sai, feature sai, profile metadata sai, thiếu segment coverage, /segments hỏng), (9) CLI/runner sinh fixture runtime: artifact + manifest đúng, guard không ghi đè, exit code, `--clean` an toàn (từ chối project root/`.`/temp root/drive root/ngoài phạm vi, **và thư mục thường không có manifest fixture hoặc manifest lạ** như `data/output`; sentinel chứng minh không xóa nhầm), `--as-of-date` tùy chỉnh (ví dụ `2027-01-15`) vẫn ra 100 rows + đúng phân bố + report COMPLETE + transaction trước cutoff, và (10) runner đối soát ghi `reconciliation_report.json` với `passed=True`; không cần API server/Streamlit.

## 8. Format báo lỗi

Mỗi check có `passed`, `expected`, `actual`, và `differences: list[Difference]`; mỗi `Difference` gồm `customer_id` (nếu áp dụng), `field`, `expected`, `actual`. Ba test âm chứng minh không PASS giả (`report.passed == False`) với `Difference` truy vết được:
- segment sai -> `Difference(customer_id, field="segment.segment", expected="VIP", actual="Inactive")`;
- feature sai -> `Difference(customer_id, field="profile.features.total_revenue", expected=<nguồn>, actual="999999.99")`;
- metadata sai -> `Difference(customer_id, field="profile.meta.run_id", expected=<source_run_id>, actual="tampered-run-id")`.

`ReconciliationReport.to_dict()` cho JSON-serializable (Decimal -> string). Helper `write_reconciliation_report(report, report_dir, run_id)` ghi `reconciliation_report.json` vào `report_dir/sprint2/<run_id>/` - **artifact runtime, không commit** (test ghi vào tmp).

## 9. Giới hạn

- Fixture là **mock acceptance/reconciliation**, **không** phải production data; hotel `star_rating`/`description`/timestamp là placeholder kỹ thuật.
- Đối soát chứng minh tính nhất quán nội bộ dataset/API/Dashboard trên một snapshot; không phải bằng chứng tích hợp với Team A live hay downstream consumer thật (thuộc `S2-INT-01`).
- Bộ 100 customer là phân bố thiết kế để phủ đủ 6 segment và các nhánh precedence/fallback, không đại diện phân phối thực tế ở quy mô lớn.
- Ladder cohort **chưa** nằm trong fixture: cần Team A cấp marker hoặc danh sách ID không PII trước đã, không suy ra từ email prefix hay bất kỳ dữ liệu seed nào của Team A.
