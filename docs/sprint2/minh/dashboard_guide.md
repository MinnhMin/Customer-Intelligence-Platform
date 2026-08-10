# Hướng dẫn sử dụng Customer Intelligence Dashboard (Sprint 2)

Tài liệu hướng dẫn thực hành dành cho **Marketing / CRM / người vận hành Dashboard**.
Mục tiêu là giúp bạn mở, đọc và làm mới Dashboard đúng cách, hiểu ba khu vực phân tích
và xử lý tình huống dữ liệu chưa sẵn sàng — mà không cần đọc code.

> **Trạng thái:** Sprint 2, RFM-only, rule ở mức approved draft. Segment Distribution
> và VIP List lấy từ Customer Score Dataset đã publish; Revenue Distribution truy vết
> `total_revenue` đã publish từ Customer Feature Dataset Sprint 1 cùng snapshot nguồn.
> Số liệu minh họa trong tài liệu này không phải production.

---

## 1. Mục đích, phạm vi và nguyên tắc

**Mục đích.** Dashboard cho cái nhìn tổng quan về khách hàng theo segment và giá trị:
phân bố segment, doanh thu theo segment, và danh sách khách VIP cần ưu tiên.

**Phạm vi.** Ba khu vực phân tích trên nền **một** Customer Score Dataset đã publish.
Dashboard toàn tiếng Việt, ưu tiên tính đúng và khả năng làm mới.

**Nguyên tắc cốt lõi — Dashboard chỉ đọc:**

- Dashboard **chỉ đọc artifact đã publish**; nó **không** tự tính lại score hay
  segment. Mọi con số đến từ dữ liệu đã kiểm định của pipeline.
- Khi artifact hiện tại lỗi/không hợp lệ, Dashboard **không** hiển thị dữ liệu cũ như
  dữ liệu hợp lệ — nó dừng và báo trạng thái.
- Người vận hành **không** sửa dữ liệu trong Dashboard; muốn đổi số liệu thì phải để
  Team B phát hành lại score dataset.

---

## 2. Cài đặt và chạy (local demo)

**Cài dependency** (kèm Streamlit và Altair):

```powershell
python -m pip install -e ".[dashboard]"
```

**Cấu hình run ID.** Trong file `.env` (đây là nội dung ghi vào file, không phải lệnh
PowerShell), trỏ tới Customer Score Dataset đã publish:

```dotenv
SCORE_DATASET_RUN_ID=<run_id của Customer Score Dataset do Team B phát hành>
```

Dashboard được điều khiển bởi **một** run ID duy nhất là `SCORE_DATASET_RUN_ID`. Từ
đó nó tự truy vết dữ liệu doanh thu về đúng snapshot nguồn Sprint 1 (không cần cấu
hình thêm).

**Chạy Dashboard:**

```powershell
streamlit run src/customer_intelligence/dashboard/app.py
```

Trình duyệt sẽ mở giao diện "Customer Intelligence Overview".

---

## 3. Đọc sidebar: metadata snapshot

Thông tin về nguồn dữ liệu nằm ở **sidebar** bên trái, mục "Thông tin snapshot dữ
liệu". Luôn kiểm các giá trị này để biết mình đang xem snapshot nào:

| Trường | Ý nghĩa |
|---|---|
| `as_of_date` (Ngày dữ liệu) | Ngày chốt snapshot của toàn bộ số liệu đang xem |
| `run_id` | Định danh Customer Score Dataset đang hiển thị |
| `source_run_id` | Snapshot nguồn Sprint 1 mà doanh thu được truy vết về |
| `data_version` | Phiên bản dữ liệu |
| Thời điểm làm mới | Lúc Dashboard đọc lại artifact gần nhất |

Khi báo cáo hay chụp màn hình cho team khác, nên kèm `as_of_date` và `run_id` để mọi
người biết đang nói về cùng một snapshot.

---

## 4. Làm mới dữ liệu

Sau khi **Team B phát hành score dataset release mới**:

1. Cập nhật `SCORE_DATASET_RUN_ID` trong `.env` sang run mới (hoặc để Team B publish
   artifact mới cho cùng run ID).
2. Bấm nút **"Làm mới dữ liệu"** ở góc trên bên phải Dashboard.

Mỗi lần làm mới, Dashboard đọc lại cấu hình và artifact từ đĩa; cả ba khu vực cùng
được dựng từ **một snapshot nhất quán**. Không cần sửa source code.

Lưu ý: khi Team B republish cho cùng run ID, một lần phát hành hợp lệ phải cập nhật
**đồng bộ** cả dataset lẫn report đi kèm. Nếu chỉ file dữ liệu bị đổi mà report không
đổi, Dashboard sẽ báo lỗi thay vì hiển thị số liệu lệch — đây là hành vi đúng, đừng cố
"chữa" bằng cách sửa file.

---

## 5. Ba khu vực phân tích

Đầu trang có bốn thẻ KPI (Khách được chấm điểm, Tổng doanh thu, Khách VIP, Khách nguy
cơ rời bỏ). Bên dưới là ba khu vực chính.

### 5.1. Segment Distribution (Phân bố khách hàng theo segment)

- Hiển thị **số lượng (count)** và **tỷ lệ %** khách hàng cho **đủ sáu segment** chính
  thức: VIP, High Value, Potential, New Customer, Inactive, Churn Risk.
- Một segment có **count = 0 vẫn hợp lệ** và vẫn được hiển thị — nghĩa là snapshot này
  không có khách nào rơi vào segment đó, **không** phải lỗi.
- Dòng insight nêu segment đông nhất. Bảng chi tiết nằm trong mục "Xem bảng chi tiết".

Đây là phân bố khách hàng, **khác** với danh mục `/segments` của API (danh mục chỉ mô
tả sáu segment, không có số lượng).

### 5.2. Revenue Distribution (Doanh thu theo segment)

- Hiển thị **tổng doanh thu theo từng segment**, dựa trên `total_revenue` của Sprint 1,
  join theo `customer_id`.
- Khách **thiếu / không truy được doanh thu nguồn** bị **loại khỏi tổng** và Dashboard
  ghi rõ số lượng khách này. **Không** hiểu doanh thu thiếu là `0`.
- Khi **toàn bộ** nguồn doanh thu không truy vết được, KPI "Tổng doanh thu" hiển thị
  **N/A** và khu Revenue báo rõ lý do — Dashboard **không** hiển thị `0` để tránh gây
  hiểu nhầm.

Nói cách khác: `0` nghĩa là "doanh thu bằng không đã xác nhận", còn thiếu nguồn thì
được nêu tách bạch, không trộn thành `0`.

### 5.3. VIP List (Khách VIP cần ưu tiên)

- **Chỉ** gồm khách có `segment == "VIP"`.
- Thứ tự: **`customer_score` giảm dần**, sau đó **`customer_id` tăng dần** (khi cùng
  điểm).
- Có **phân trang tại giao diện**: chọn số dòng mỗi trang (10 / 20 / 50 / 100, mặc định
  20), nút "Trang trước" / "Trang sau", và nhãn kiểu "Hiển thị 21–40 / 137 khách VIP".
  Cột "Hạng" giữ đúng thứ hạng trong **toàn danh sách** (trang 2 với 20 dòng bắt đầu từ
  hạng 21).
- Phân trang **chỉ là hiển thị**: nó không đổi thứ tự nghiệp vụ hay điểm số.
- Không hiển thị PII. Khi không có khách VIP nào, khu này hiện thông báo trống (không
  có control phân trang).

---

## 6. Xử lý trạng thái "not ready" / "corrupt"

Khi Dashboard không hiển thị dữ liệu, nó báo một trong hai trạng thái. **Nguyên tắc:
không tự sửa dữ liệu.**

| Trạng thái | Ý nghĩa thường gặp | Người vận hành nên làm gì |
|---|---|---|
| **Not ready** (chưa sẵn sàng) | Thiếu `SCORE_DATASET_RUN_ID` hoặc chưa tìm thấy file dataset | Kiểm lại cấu hình `.env`, trỏ đúng run đã publish, rồi bấm Làm mới |
| **Corrupt** (không đọc được) | Artifact không hợp lệ, lineage/checksum không khớp, schema sai, hoặc metadata snapshot không thống nhất | **Không** sửa file thủ công; báo Team B **phát hành lại** score dataset đồng bộ dataset + report |

Trong cả hai trường hợp, việc của người vận hành là kiểm tra **cấu hình / artifact**
hoặc yêu cầu Team B phát hành lại — **không** chỉnh sửa dữ liệu để "ép" Dashboard hiển
thị.

Trường hợp riêng: nếu chỉ **nguồn doanh thu** (Feature Dataset Sprint 1) thiếu/hỏng,
Segment Distribution và VIP List vẫn chạy; chỉ khu Revenue báo rõ không truy vết được
(không hiển thị `0`).

---

## 7. Giới hạn PII

- Dashboard **không** hiển thị `email`, `phone`, `birthday` hay PII khác — kể cả trong
  VIP List.
- Đơn vị doanh thu theo định nghĩa Sprint 1 (`total_revenue`); Dashboard hiển thị giá
  trị số, không quy đổi tiền tệ.

---

## Tài liệu liên quan

- [Segmentation Rule Definition](../vuong020304/segmentation_rule_definition.md) — ý nghĩa và rule của sáu segment (`S2-DOC-02`).
- [Score Formula](score_formula.md) — công thức RFM-only và ý nghĩa `customer_score` (`S2-DOC-03`).
- [Reconciliation / Validation Evidence](reconciliation_implementation.md) — đối soát dataset ↔ API ↔ Dashboard, đầu vào cho Sprint 2 Validation Report (`S2-ANL-04`; Validation Report `S2-DATA-04` là artifact runtime `sprint2_validation_report.json`).
- [Dashboard Implementation Evidence](dashboard_implementation.md) — bằng chứng triển khai và chi tiết kỹ thuật Dashboard (`S2-ANL-03`).
