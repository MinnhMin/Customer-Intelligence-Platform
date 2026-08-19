# Hướng dẫn sử dụng Customer Intelligence Dashboard (Sprint 2)

Tài liệu hướng dẫn thực hành dành cho **Marketing / CRM / người vận hành Dashboard**.
Mục tiêu là giúp mở, đọc và làm mới Dashboard đúng cách, hiểu bốn khu vực phân tích
và xử lý tình huống dữ liệu chưa sẵn sàng — mà không cần đọc code.

> **Trạng thái:** Sprint 2, RFM-only, rule ở mức approved draft. Segment Distribution
> và VIP List lấy từ Customer Score Dataset đã publish; Revenue Distribution truy vết
> `total_revenue` đã publish từ Customer Feature Dataset Sprint 1 cùng snapshot nguồn.
> Số liệu minh họa trong tài liệu này không phải production.

---

## 1. Mục đích, phạm vi và nguyên tắc

**Mục đích.** Dashboard cho cái nhìn tổng quan về khách hàng theo nhóm và theo giá trị:
phân bố nhóm, doanh thu theo nhóm, xếp hạng khách theo tổng doanh thu, và danh sách
khách VIP.

**Phạm vi.** Bốn khu vực phân tích trên nền **một** Customer Score Dataset đã publish,
cộng doanh thu và tên hiển thị truy từ snapshot Sprint 1 tương ứng. Dashboard toàn tiếng
Việt, ưu tiên tính đúng và khả năng làm mới.

**Về danh tính.** Dashboard chỉ hiển thị `customer_id` và tên hiển thị. Không có email,
số điện thoại, ngày sinh, giới tính, quốc tịch hay thời điểm tạo/cập nhật hồ sơ — các
trường này không được đưa vào dữ liệu của Dashboard ngay từ tầng đọc, nên chúng không
thể xuất hiện trên giao diện. Khách không có tên trong hồ sơ hiển thị "Không có".

**Về màu sắc.** Sáu nhóm dùng bảng màu cố định, chia ba dải để đọc nhanh: VIP và High
Value màu xanh dương (đậm rồi nhạt), Potential và New Customer màu xám trung tính,
Inactive màu cam và Churn Risk màu đỏ. Màu chỉ hỗ trợ đọc nhanh — tên nhóm nằm trên trục
và số liệu ghi ngay cạnh cột, nên biểu đồ vẫn đọc được đầy đủ nếu bỏ qua màu. **Đỏ ở đây
chỉ có nghĩa Churn Risk**, không phải cảnh báo lỗi dữ liệu hay lỗi hệ thống.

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

## 3. Đọc sidebar: điều hướng và metadata snapshot

Sidebar bên trái có ba nút chọn màn hình ở trên cùng, nút của màn hình đang xem được tô
đậm. Dưới đó là thông tin snapshot, chia hai lớp: ngày dữ liệu, trạng thái lớp
Recommendation và danh sách sáu nhóm chính thức hiển thị ngoài sáng; phần metadata phục
vụ đối soát nằm trong mục **Nguồn dữ liệu** mặc định đóng.

Mở mục "Nguồn dữ liệu" để biết mình đang xem snapshot nào:

| Trường | Ý nghĩa |
|---|---|
| `as_of_date` (Ngày dữ liệu) | Ngày chốt snapshot của toàn bộ số liệu đang xem |
| `run_id` | Định danh Customer Score Dataset đang hiển thị |
| `run_id` (Recommendation Dataset) | Định danh Recommendation Dataset đang phục vụ, hoặc `n/a` khi lớp này chưa sẵn sàng |
| `rule_version` (recommendation) | Phiên bản bộ rule recommendation của run đó; rule phân nhóm có phiên bản riêng |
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
2. Bấm nút **"Làm mới dữ liệu đã publish"** ở góc trên bên phải Dashboard.

Mỗi lần làm mới, Dashboard đọc lại cấu hình và artifact từ đĩa; các khu vực cùng được
dựng từ **một snapshot nhất quán**. Không cần sửa source code.

Nút này đọc lại **artifact**, không đọc lại quy tắc. Dashboard không nạp file quy tắc
nào, nên đổi quy tắc thì phải chạy lại pipeline và trỏ sang run mới — xem
[Dashboard Guide Sprint 3](../../sprint3/minh/customer_intelligence_dashboard_v1_usage.md).

Lưu ý: khi Team B republish cho cùng run ID, một lần phát hành hợp lệ phải cập nhật
**đồng bộ** cả dataset lẫn report đi kèm. Nếu chỉ file dữ liệu bị đổi mà report không
đổi, Dashboard sẽ báo lỗi thay vì hiển thị số liệu lệch — đây là hành vi đúng, đừng cố
"chữa" bằng cách sửa file.

---

## 5. Các khu vực phân tích

Đầu trang có bốn thẻ KPI: Số khách hàng, Tổng doanh thu (USD), Khách VIP, Khách có nguy
cơ rời bỏ. Bên dưới là bốn khu vực.

**Về đơn vị tiền tệ.** Mọi con số tiền trên Dashboard là **USD**, vì Sprint 1 chỉ nhận
giao dịch USD và cách ly các loại tiền khác. Đây là phạm vi hiện tại, **không** phải
tuyên bố rằng USD là đơn vị tiền tệ của production — câu hỏi đó còn chờ Team A và Lead.

**Cách đọc điểm.** Điểm khách hàng theo thang **0–100**. Ba cột Gần đây (R) / Tần suất
(F) / Chi tiêu (M) là ba thành phần RFM theo thang **1–5**: lần đặt gần nhất, số lần đặt,
và mức chi tiêu. Điểm cao ở một thành phần không kéo theo điểm cao ở hai thành phần kia.
Ba nhãn này giống nhau ở mọi màn hình, kể cả màn hình Chi tiết khách hàng.

### 5.1. Segment Distribution (Phân bố khách hàng theo segment)

- Hiển thị **số lượng (count)** và **tỷ lệ %** khách hàng cho **đủ sáu segment** chính
  thức: VIP, High Value, Potential, New Customer, Inactive, Churn Risk.
- Một segment có **count = 0 vẫn hợp lệ** và vẫn được hiển thị — nghĩa là snapshot này
  không có khách nào rơi vào segment đó, **không** phải lỗi.
- Dòng insight nêu nhóm đông nhất kèm tỷ lệ. Số liệu thô nằm trong mục "Xem số liệu
  gốc".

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

### 5.3. Khách hàng theo tổng doanh thu

Bảng xếp hạng khách theo **số tiền đã thu được**, phục vụ câu hỏi "ai chi nhiều nhất".

- Nguồn: `total_revenue` của Sprint 1 — tổng các giao dịch thanh toán thành công, phạm
  vi USD hiện tại. Dashboard **không** tính lại con số này.
- Thứ tự: doanh thu giảm dần, sau đó `customer_id` tăng dần khi bằng nhau.
- Doanh thu **bằng 0 là giá trị thật** và vẫn được xếp hạng.
- Khách **không xác định được doanh thu** thì **không** xếp hạng, và Dashboard ghi rõ số
  lượng bị loại. Họ **không** bị tính thành 0 — đó là hai chuyện khác nhau.
- Trang đầu là Top 10; có hơn 10 khách đủ điều kiện thì hiện phân trang, cột "Hạng" giữ
  đúng thứ hạng trong toàn bảng.

**Bảng này khác Danh sách khách VIP ở mục 5.4.** Một khách điểm cao nhưng chi ít sẽ đứng
thấp ở đây, và ngược lại. Không bảng nào thay thế bảng nào: câu hỏi "ai thuộc nhóm VIP
hoặc được chấm điểm cao hơn" và
"ai chi nhiều nhất" có hai câu trả lời khác nhau.

### 5.4. Danh sách khách VIP

- **Chỉ** gồm khách có `segment == "VIP"`.
- Thứ tự: **`customer_score` giảm dần**, sau đó **`customer_id` tăng dần** (khi cùng
  điểm).
- Có **phân trang tại giao diện** khi danh sách dài hơn một trang: chọn số dòng mỗi
  trang (10 / 20 / 50 / 100, mặc định 20), nút "Trang trước" / "Trang sau", và nhãn kiểu
  "Hiển thị 21–40 / 137 khách VIP". Cột "Hạng" giữ đúng thứ hạng trong **toàn danh
  sách**. Danh sách ngắn hơn một trang thì các control này được ẩn vì chúng không đổi
  được gì.
- Phân trang **chỉ là hiển thị**: nó không đổi thứ tự nghiệp vụ hay điểm số.
- Bảng **không** hiển thị mã quy tắc `SEG_VIP`. Đó là định danh của *rule phân khúc*,
  không phải tên nhóm; để cạnh các cột tiếng Việt rất dễ bị đọc nhầm thành tên nhóm. Mã
  này vẫn nằm trong dữ liệu tổng hợp cho việc đối soát.
- Khi không có khách VIP nào, khu này hiện thông báo trống.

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
phân bố khách theo nhóm và Danh sách khách VIP vẫn chạy — cả hai chỉ cần Customer Score
Dataset. Hai khu vực còn lại thì không:

- **Doanh thu theo nhóm** báo rõ không truy vết được nguồn, và **không** hiển thị `0`.
- **Khách hàng theo tổng doanh thu** không xếp hạng được ai, vì mọi khách đều rơi vào
  trạng thái doanh thu không xác định. Bảng hiện thông báo trống kèm số khách bị loại.
  Đây **không** phải "tất cả khách đều có doanh thu 0".

---

## 7. Giới hạn dữ liệu định danh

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
- [Customer Intelligence Dashboard v1.0 Usage Guide](../../sprint3/minh/customer_intelligence_dashboard_v1_usage.md) — hai màn hình Sprint 3 (Kết quả gợi ý, Chi tiết khách hàng), bằng chứng áp dụng quy tắc và runbook đổi bộ quy tắc (`S3-ANL-04`).
