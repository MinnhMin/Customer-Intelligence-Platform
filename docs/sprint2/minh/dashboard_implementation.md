# S2-ANL-03 Dashboard - Implementation Evidence

> **Baseline tại thời điểm nghiệm thu S2-ANL-03; không phải mô tả UI hiện hành.**
> Tài liệu này ghi lại bố cục, nhãn và quy trình vận hành **đúng như lúc nghiệm thu**, và
> được giữ nguyên làm hồ sơ. Dashboard đã thay đổi sau đó: thêm khu vực xếp hạng khách
> theo tổng doanh thu, đổi nhãn cho người đọc ngoài Team B, chuyển điều hướng và metadata
> trong sidebar. Muốn biết giao diện và quy ước **hiện hành**, đọc
> [Dashboard Guide](dashboard_guide.md).

Tài liệu bàn giao và hướng dẫn chạy cho task **S2-ANL-03 (Dashboard đơn giản)**. Phụ thuộc: Customer Score Dataset đã publish (S2-DATA-03).

Tài liệu này là bằng chứng triển khai và hướng dẫn chạy Dashboard. Tài liệu Dashboard Guide chính thức cho Marketing thuộc phạm vi `S2-DOC-01` và **chưa** được đánh dấu DONE ở đây.

## 1. Mục tiêu và phạm vi

- Dashboard **read-only** trên nền Customer Score Dataset đã publish; **không** tính lại segmentation hay score.
- Ưu tiên tính đúng và khả năng làm mới, không đặt mục tiêu thiết kế giao diện.
- Không hiển thị PII (email, phone, birthday).
- Dùng Streamlit.

## 2. Nguồn dữ liệu và lineage

Dashboard được điều khiển bởi **một** run id duy nhất: `SCORE_DATASET_RUN_ID`.

- Score/segment đọc từ: `data/output/sprint2/<SCORE_DATASET_RUN_ID>/customer_score_dataset.json`.
- Report lineage đọc từ: `data/reports/sprint2/<SCORE_DATASET_RUN_ID>/score_dataset_result.json`.
- **Revenue** không nằm trên Customer Score Dataset. Dashboard truy vết `total_revenue` về **Sprint 1 Customer Feature Dataset** của đúng `source_run_id` ghi trong report:
  `data/output/<source_run_id>/customer_feature_dataset.json`.
  Revenue là total_revenue đã publish của Sprint 1, join theo `customer_id`; **không** tự suy diễn doanh thu.

Kiểm tra lineage khi load (bắt buộc): report phải `status == COMPLETE`, `run_id` khớp `SCORE_DATASET_RUN_ID`, `dataset_path` khớp run, và `source_run_id` **tồn tại, là string không rỗng**. Thiếu/`null`/rỗng/sai kiểu `source_run_id` -> `ScoreCorrupt`: report không truy vết được về source snapshot thì Dashboard **không** render bất kỳ phần nào (kể cả Segment Distribution/VIP List), chứ không chỉ tắt Revenue.

Kiểm tra schema Customer Score Dataset khi load (bắt buộc, không tự tính lại score/segment): mỗi row phải hợp lệ - `customer_id` là **số nguyên dương thực sự** (chuỗi như `"1"` bị từ chối, không coercion) và không trùng; `segment` thuộc đúng sáu giá trị; `recency_score`/`frequency_score`/`monetary_score` là int 1..5; `customer_score` là int 0..100; `rule_id`/`rule_version`/`formula_version`/`score_basis` là string không rỗng; scope RFM-only hiện tại (`score_basis == "RFM_ONLY"`, `engagement_score == null`, `active_components == ["R","F","M"]`); `as_of_date` là ISO date hợp lệ và `data_version` không rỗng. Toàn dataset phải cùng một `as_of_date` và một `data_version`. Bất kỳ vi phạm schema hoặc metadata snapshot không thống nhất -> `ScoreCorrupt`, **không** render với warning.

Ép `customer_id` là int giúp lookup revenue (khóa int) và sắp xếp VIP List luôn đúng; chuỗi số sẽ khiến customer bị tính thiếu revenue hoặc sort sai nên bị từ chối ngay từ loader.

Kiểm tra identity artifact khi load (bắt buộc, không sửa report trong runtime): dùng để đảm bảo dataset trên đĩa đúng là artifact mà report đã publish, không phải bản bị chỉnh/stale/copy từ run khác:

- `report.dataset_checksum` phải tồn tại và là string không rỗng; thiếu/sai -> `ScoreCorrupt`.
- Tính lại sha256 của `customer_score_dataset.json` bằng `storage.snapshots.checksum_file` (đúng convention pipeline ghi trong `score_dataset_result.json`); không khớp `dataset_checksum` -> `ScoreCorrupt`.
- Mỗi score row phải có `run_id` là string không rỗng và **đúng bằng** `SCORE_DATASET_RUN_ID`; thiếu hoặc khác -> `ScoreCorrupt`.

Vì vậy khi refresh cùng một run id, một lần republish hợp lệ phải cập nhật **đồng bộ** cả dataset lẫn report (`dataset_checksum` mới); nếu chỉ sửa file dataset mà không cập nhật report, Dashboard sẽ báo `ScoreCorrupt` thay vì hiển thị dữ liệu lệch.

## 3. Bố cục và ba phần chính

Giao diện là business dashboard, toàn bộ tiếng Việt, theo thứ tự ưu tiên: Header (tiêu đề "Customer Intelligence Overview" + mô tả read-only + nút "Làm mới dữ liệu" ở nhóm riêng) -> hàng 4 KPI card (Khách được chấm điểm, Tổng doanh thu, Khách VIP, Khách nguy cơ rời bỏ) -> khu phân tích 2 cột (chart + một dòng insight, bảng thô nằm trong expander) -> section VIP nổi bật. Thông tin snapshot dữ liệu đặt ở **sidebar**. Chart dùng Altair (khai báo trực tiếp trong `pyproject.toml`, xem mục 4.1) với title/axis/tooltip, có headroom bên phải để nhãn giá trị không bị cắt, và palette phân biệt sáu segment: VIP teal `#0F9D8B`, High Value xanh dương `#3B6FB6`, Potential tím `#7868C8`, New Customer amber `#E9A23B`, Inactive xám slate `#8B95A1`, Churn Risk đỏ `#D95D4D`. Palette được cố định theo từng segment (explicit domain->range) trên cả "Segment Distribution" và "Revenue by Segment", nên màu mỗi segment không đổi giữa hai chart và giữa các lần refresh. Đặc biệt Potential và New Customer dùng màu tương phản (tím vs amber) để dễ phân biệt khi snapshot chỉ có hai segment này.

1. **Segment Distribution** - đủ sáu segment chính thức (VIP, High Value, Potential, New Customer, Inactive, Churn Risk); count và tỷ lệ %; segment không có customer vẫn hiện count 0; insight nêu segment đông nhất.
2. **Revenue Distribution** - tổng doanh thu theo segment dựa trên total_revenue Sprint 1; hiển thị rõ nguồn (đường dẫn artifact) và số customer thiếu revenue (bị loại khỏi tổng, **không** coi là 0); insight nêu segment doanh thu cao nhất. Khi nguồn revenue không truy vết được, KPI doanh thu hiện **N/A** và khu Revenue báo rõ, không hiển thị 0.
3. **VIP List** ("Khách VIP cần ưu tiên") - chỉ `segment == "VIP"`; hiển thị cột `Hạng`, `customer_id`, `customer_score`, R/F/M score, `rule_id`; sắp xếp giảm dần theo `customer_score`, sau đó `customer_id`; không lộ PII; có empty state khi không có VIP. Bảng có **phân trang tại UI** (local pagination) bằng Streamlit thuần: page-size selector `10 / 20 / 50 / 100` (mặc định `20`), nút "Trang trước"/"Trang sau" (disable hợp lý ở trang đầu/cuối), và nhãn "Hiển thị 21–40 / 137 khách VIP" cùng "Trang X / Y". Chỉ dữ liệu của trang hiện tại được đưa vào bảng; cột `Hạng` giữ đúng thứ hạng trong toàn danh sách (trang 2 với page size 20 bắt đầu từ hạng 21). Phân trang **chỉ là hiển thị**: không đổi scoring, score dataset hay thứ tự nghiệp vụ - vẫn sort `customer_score` giảm dần rồi `customer_id` tăng dần từ `vip_list()`. Trang hiện tại lưu trong `st.session_state`; đổi page size đưa về trang 1, và nếu danh sách VIP co lại khiến trang hiện tại vượt phạm vi thì tự clamp về trang hợp lệ. Khi có 0 VIP: giữ empty state, không hiển thị control phân trang. Logic tính số trang/cắt trang/clamp nằm ở helper thuần `paginate_vips()` trong `presentation.py` (không import Streamlit) để unit-test được; `app.py` chỉ lo widget/session state và render.

Metadata kỹ thuật (`run_id`, `source_run_id`, `data_version`, thời điểm refresh; `as_of_date` được nhấn mạnh) đặt ở sidebar, không chiếm vị trí đầu trang. Chart adapt màu trục/lưới theo light/dark theme; màu định danh segment giữ cố định.

Các helper hiển thị thuần (format, KPI, insight, bảng, palette) tách ở [presentation.py](../../../src/customer_intelligence/dashboard/presentation.py) (không phụ thuộc Streamlit, có test riêng); [app.py](../../../src/customer_intelligence/dashboard/app.py) chỉ lo layout. Việc redesign UI **không** đổi logic đọc artifact, validation, checksum, lineage hay aggregation.

## 4. Cấu hình và chạy Dashboard

### 4.1. Cài dependency

Extra `dashboard` khai báo trực tiếp cả Streamlit lẫn Altair (`app.py` import Altair trực tiếp, không dựa gián tiếp qua Streamlit):

```powershell
python -m pip install -e ".[dashboard]"
```

### 4.2. Cấu hình run id

Trong `.env` (nội dung ghi vào file, không phải lệnh PowerShell):

```dotenv
SCORE_DATASET_RUN_ID=<run_id của Customer Score Dataset (S2-DATA-03)>
```

### 4.3. Chạy

```powershell
streamlit run src/customer_intelligence/dashboard/app.py
```

### 4.4. Làm mới (refresh)

- Đổi `SCORE_DATASET_RUN_ID` trong `.env` (hoặc publish artifact mới cho cùng run id), rồi bấm nút **Refresh** trên Dashboard.
- Mỗi lần refresh đọc lại config và artifact từ đĩa; cả ba phần cùng dựng từ một snapshot nhất quán. Không cần sửa source code.

## 5. Xử lý lỗi

| Tình huống | Hành vi Dashboard |
| --- | --- |
| Thiếu `SCORE_DATASET_RUN_ID` | Báo "not ready" + hướng dẫn cấu hình; không hiển thị dữ liệu |
| Không tìm thấy file dataset | Báo "not ready"; không hiển thị dữ liệu |
| JSON không hợp lệ, `customer_id` trùng, `customer_id` không phải int dương (vd chuỗi `"1"`) | Báo "corrupt"; không hiển thị dữ liệu |
| Row schema sai (segment ngoài 6, score sai kiểu/ngoài range, field bắt buộc thiếu/rỗng, sai scope RFM-only) | Báo "corrupt"; không hiển thị dữ liệu |
| `as_of_date`/`data_version` không thống nhất giữa các row | Báo "corrupt"; không hiển thị dữ liệu |
| Thiếu/sai `dataset_checksum`, checksum thực tế không khớp report (file bị sửa/stale) | Báo "corrupt"; không hiển thị dữ liệu |
| Row có `run_id` thiếu hoặc khác `SCORE_DATASET_RUN_ID` (dataset từ run khác) | Báo "corrupt"; không hiển thị dữ liệu |
| Report không `COMPLETE` / lineage lệch / thiếu report / thiếu-sai `source_run_id` | Báo "corrupt"; không hiển thị dữ liệu |
| Feature Dataset (nguồn revenue) thiếu/hỏng | Segment Distribution + VIP List vẫn chạy; Revenue Distribution báo rõ không truy vết được, **không** hiển thị 0 gây hiểu nhầm |

Nguyên tắc: khi artifact hiện tại lỗi, không hiển thị dữ liệu cũ như dữ liệu hợp lệ.

## 6. Kiến trúc và khả năng tái sử dụng cho S2-ANL-04

- [repository.py](../../../src/customer_intelligence/dashboard/repository.py) - load snapshot + truy vết revenue + lineage; tái dùng reader/lineage của `api.repository`.
- [aggregations.py](../../../src/customer_intelligence/dashboard/aggregations.py) - hàm thuần (không phụ thuộc Streamlit/đĩa) cho segment distribution, revenue distribution, VIP list. Đây là "một nguồn sự thật" về tổng hợp để `S2-ANL-04` đối soát dataset/API/Dashboard tái sử dụng.
- [app.py](../../../src/customer_intelligence/dashboard/app.py) - lớp Streamlit duy nhất; chỉ dựng UI từ snapshot + aggregations.

## 7. Tests

```powershell
python -m pytest tests/dashboard/test_dashboard.py -q
```

Phủ: đủ sáu segment gồm count 0; count/tỷ lệ; revenue aggregation và xử lý thiếu revenue; lọc/sắp xếp VIP; phân trang VIP List (`paginate_vips()`: 0 dòng, dưới một trang, nhiều trang, trang cuối ít dòng, clamp trang vượt phạm vi, các page size hợp lệ, và bất biến giữ nguyên thứ tự đầu vào); các lỗi thiếu/sai artifact và lineage; refresh nạp snapshot mới (đổi run id hoặc đổi artifact) không cần sửa source.

## 8. Giới hạn

- Dashboard chỉ đọc artifact có sẵn trên đĩa; không tự sinh artifact.
- Đối soát chính thức KPI/Revenue/VIP giữa dataset, API và Dashboard thuộc `S2-ANL-04`
  và đã được triển khai tại [reconciliation_implementation.md](reconciliation_implementation.md);
  Dashboard chỉ cung cấp snapshot và các aggregation mà reconciliation dùng lại.
- Đơn vị revenue theo định nghĩa Sprint 1 (total_revenue); Dashboard hiển thị giá trị số, không quy đổi tiền tệ.
