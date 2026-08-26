# S3-ANL-04 - Customer Intelligence Dashboard v1.0 Usage Guide

| Trường | Giá trị |
|---|---|
| **Task** | `S3-ANL-04` - Hoàn thiện Dashboard với Recommendation và explanation |
| **Đối tượng** | Người dùng Dashboard trong và ngoài Team B, Lead, Team C |
| **Nguồn dữ liệu** | Artifact đã publish của Sprint 1, Sprint 2 và Sprint 3 |
| **Môi trường đang phục vụ** | AWS EC2 sau Caddy, tại gốc hostname công khai `customer-intelligence.duckdns.org` — **không phải** demo Render của Sprint 2; xem mục 12.1 |
| **Chạy local bằng** | `streamlit run src/customer_intelligence/dashboard/app.py` (mục 10) |
| **Tài liệu liên quan** | [API Guide v1](customer_intelligence_api_usage_v1.md), [Dashboard Sprint 2](../../sprint2/minh/dashboard_guide.md) |

Dashboard **không tính lại** bất kỳ quy tắc nghiệp vụ nào. Nó đọc các file kết quả
đã được pipeline ghi ra và hiển thị đúng những gì trong đó. Score, segment,
gợi ý, mã quy tắc và lý do gợi ý đều do pipeline quyết định.

Điều đó không có nghĩa Dashboard không thể sai: nó vẫn join dữ liệu giữa các artifact,
tính tổng hợp và dựng giao diện, nên vẫn có thể có lỗi triển khai. Khi thấy chênh lệch,
cần đối chiếu cả ba: artifact, quy tắc và Dashboard. Mục 13 mô tả phép đối chiếu tự động
làm đúng việc này.

## 1. Vài thuật ngữ, giải thích ngắn

| Thuật ngữ | Nghĩa |
|---|---|
| **Snapshot** | Tập artifact mà Dashboard đang phục vụ: kết quả của **ba** lần chạy nối với nhau — Sprint 1 (hồ sơ và feature), Sprint 2 (score và segment), Sprint 3 (gợi ý). Mỗi lần chạy sau ghi lại run ID của lần chạy trước mà nó dựa vào, và Dashboard kiểm các liên kết đó khớp nhau trước khi hiển thị. Mọi màn hình đọc từ cùng một tập này, không trộn giữa các lần chạy khác nhau |
| **Run ID** | Định danh của một lần chạy. Có ba loại dùng ở đây: Sprint 1 (`source_run_id`), Customer Score Dataset (`SCORE_DATASET_RUN_ID`) và Recommendation Dataset (`RECOMMENDATION_DATASET_RUN_ID`) |
| **`as_of_date`** | Mốc ngày nghiệp vụ mà snapshot được tính tới. Không phải ngày mở Dashboard |
| **Quy tắc phân nhóm** | Bộ quy tắc của Sprint 2, quyết định khách thuộc nhóm nào (VIP, Churn Risk, ...). Có mã và phiên bản **riêng** |
| **Quy tắc gợi ý** | Bộ quy tắc của Sprint 3, quyết định khách nhận gợi ý nào. Cũng có mã và phiên bản riêng, **được phép khác** phiên bản quy tắc phân nhóm |
| **`rule_version`** | Phiên bản bộ quy tắc gợi ý đang chạy. Trên giao diện gọi là *Phiên bản quy tắc gợi ý* |
| **`ruleset_checksum`** | Vân tay của đúng bộ quy tắc đã tạo ra lần chạy đó. Hai lần chạy cùng `rule_version` nhưng khác `ruleset_checksum` là hai bộ quy tắc khác nhau |
| **Quarantine** | Dòng dữ liệu bị pipeline loại khỏi kết quả vì không đạt điều kiện, có ghi lại số lượng. Bị loại chứ không phải bị mất |
| **Fallback invariant** | Kết quả một phép kiểm của pipeline, hiển thị nguyên văn `APPLIED` hoặc `NOT_APPLICABLE`. `NOT_APPLICABLE` là trạng thái bình thường với bộ quy tắc không phải canonical v1, **không** phải lỗi |
| **`SYSTEM_FALLBACK`** | Gợi ý dự phòng, dùng khi không quy tắc nào đủ điều kiện cho khách đó. Đây là kết quả hợp lệ đã được publish, không phải chỗ trống |
| **Bằng chứng áp dụng quy tắc** | Các dữ kiện pipeline đã ghi lại khi quyết định: điều kiện nào khớp với giá trị nào, hoặc vì sao phải dùng gợi ý dự phòng |
| **Lý do gợi ý (`explanation`)** | Một câu tiếng Việt dễ đọc nêu lý do khách nhận gợi ý đó, do pipeline sinh ra sẵn. Dashboard hiển thị nguyên văn, không tự viết lại |

Trên giao diện, các nhãn tiếng Việt tương ứng với trường kỹ thuật như sau. Mã kỹ thuật
(`REC-VIP-001`, `LUXURY_PACKAGE`, `SYSTEM_FALLBACK`, run ID, checksum) luôn giữ nguyên,
chỉ nhãn cột là tiếng Việt.

| Nhãn trên màn hình | Trường trong artifact |
|---|---|
| Gợi ý | `recommendation_title` |
| Mã gợi ý | `recommendation_code` |
| Gợi ý chính | `recommendation_title` kèm `recommendation_code` của dòng `rank = 1` |
| Lý do gợi ý | `explanation` |
| Mã quy tắc gợi ý | `rule_id` của Recommendation Dataset |
| Phiên bản quy tắc gợi ý | `rule_version` của Recommendation Dataset |
| Mã quy tắc phân nhóm | `rule_id` của Customer Score Dataset |
| Phiên bản quy tắc phân nhóm | `rule_version` của Customer Score Dataset |
| Gợi ý dự phòng | `rule_id = SYSTEM_FALLBACK` |

## 2. Ba màn hình

Chọn màn hình bằng ba nút xếp dọc ở đầu sidebar; nút của màn hình đang xem được tô đậm. Mỗi lần chỉ một màn hình được dựng.

| Màn hình | Nội dung | Nguồn |
|---|---|---|
| **Tổng quan** | KPI, phân bố khách theo nhóm, doanh thu theo nhóm, khách hàng theo tổng doanh thu, danh sách khách VIP | Customer Score Dataset; doanh thu lấy từ Feature Dataset Sprint 1 của cùng snapshot; tên hiển thị lấy từ Customer Profile Sprint 1 |
| **Kết quả gợi ý** | Bộ quy tắc đã dùng cho lần chạy, phân bố gợi ý, phân bố theo nhóm khách hàng và quy tắc, cùng các chỉ số của run | Recommendation Dataset và report của nó |
| **Chi tiết khách hàng** | Một khách: thông tin nhận diện, điểm, năm trường Feature Dataset Sprint 1 (doanh thu, số lần đặt, lần đặt gần nhất, mã khách sạn yêu thích và địa điểm của nó), gợi ý, lý do gợi ý và bằng chứng áp dụng quy tắc | Score Dataset, Feature Dataset Sprint 1, Recommendation Dataset; Customer Profile Sprint 1 chỉ để lấy tên hiển thị |

Riêng Customer Profile Sprint 1: Dashboard đọc nó **chỉ** để chiếu ra cặp
`customer_id` + tên hiển thị. Phép chiếu này làm ngay ở tầng đọc dữ liệu, nên các
trường còn lại của hồ sơ không đi vào dữ liệu của Dashboard và không thể xuất hiện trên
giao diện. Xem mục 9.

Feature Dataset Sprint 1 cũng vậy: Dashboard chỉ lấy **năm** trường —
`total_revenue` (doanh thu), `booking_count` (số lần đặt), `last_booking_date`
(lần đặt gần nhất), `favorite_hotel_id` (mã khách sạn hay đặt nhất) và
`favorite_location` (địa điểm của khách sạn đó). Các trường khác của Feature Dataset
không được đưa vào.

Lưu ý cách gọi: đây **không** phải năm dữ kiện đặt phòng. Trong số này có một trường
tiền (`total_revenue`) và một trường địa điểm (`favorite_location`); ba trường còn lại
mới là dữ kiện đặt phòng. Tài liệu này gọi chung là "năm trường Feature Dataset" để
tránh hiểu nhầm rằng màn hình chỉ có thông tin đặt phòng.

Dưới ba nút điều hướng, sidebar chia làm hai lớp thông tin về snapshot. Ngoài sáng là
thứ cần cho việc đọc số hằng ngày: `as_of_date`, trạng thái lớp Recommendation, và
danh sách sáu segment chính thức.

Trong mục **Nguồn dữ liệu** (mặc định đóng) là phần metadata phục vụ đối soát: run ID
của Customer Score Dataset, `source_run_id` Sprint 1, run ID của Recommendation Dataset,
`data_version`, `rule_version` và thời điểm làm mới. Khi lớp Recommendation không dùng
được, lý do cũng nằm ở đây, cạnh các run ID mà người chẩn đoán cần đọc kèm.

Việc thu gọn này không giấu lỗi: khi Recommendation `NOT_READY` hoặc `CORRUPT`, thông báo
kèm lý do vẫn hiện ngay trong thân trang ở cả màn hình Tổng quan lẫn màn hình
Kết quả gợi ý.

### 2.1. Phân trang trong Tổng quan

Phân trang chỉ thay đổi **cách hiển thị** danh sách đã được pipeline sắp xếp; không tính lại
score, segment, doanh thu hoặc thứ tự nghiệp vụ.

- **Khách hàng theo tổng doanh thu** hiển thị 10 khách mỗi trang. Cột **Hạng** là hạng trong
  toàn bộ danh sách, nên trang hai bắt đầu từ hạng 11, không quay lại hạng 1.
- **Danh sách khách VIP** mặc định hiển thị 20 khách mỗi trang. Khi có hơn 20 VIP, người đọc
  có thể chọn 10, 20, 50 hoặc 100 dòng mỗi trang; khi có từ 20 VIP trở xuống, control này không
  hiện vì không thể thay đổi kết quả trên màn hình.
- Nhãn `Hiển thị X–Y / N ...` và `Trang X / Y` nói rõ phạm vi hiện tại. **Trang trước** bị khóa
  ở trang đầu, **Trang sau** bị khóa ở trang cuối.
- Đổi số dòng mỗi trang hoặc chuyển sang màn hình khác rồi quay lại Tổng quan đưa danh sách VIP
  về trang 1. Khi snapshot mới làm danh sách ngắn lại, Dashboard tự đưa trang hiện tại về trang
  hợp lệ.

Refresh hoặc snapshot mới có thể thay đổi tổng số dòng và tổng số trang. Đừng dùng số trang của
một lần xem như thông tin lineage; provenance nằm ở sidebar.

## 3. Màn hình Chi tiết khách hàng

Tìm khách bằng một danh sách chọn có tìm kiếm, nhãn **Tìm theo mã hoặc tên khách hàng**.
Khi chưa chọn giá trị, Dashboard chưa mở chi tiết của bất kỳ khách nào. Bấm vào danh sách
và gõ mã hoặc tên: các lựa chọn lọc ngay khi gõ, không cần nhấn Enter, không phân biệt
hoa/thường và chỉ khớp chuỗi có chứa theo đúng thứ tự. Ví dụ `43` không khớp `34`. Mỗi lựa chọn có
dạng `<mã khách hàng> - <tên hiển thị>`, ví dụ `1001 - Trần Minh Hà`; chính lựa chọn này
là giá trị sẽ hiển thị sau khi chọn, không có một hàng nút gợi ý riêng.
Placeholder của control là **Nhập mã hoặc tên khách hàng**. Danh sách chỉ hiển thị khoảng
năm đến sáu dòng cùng lúc và cuộn được, nên có thể tìm toàn bộ khách mà không che phần
chi tiết bên dưới.

Giá trị màn hình thực sự dùng để tra cứu vẫn là **`customer_id`**. Danh sách không tự
chọn kết quả đầu tiên khi có nhiều khách khớp.

Tên chỉ là phần hiển thị, lấy từ đúng phép chiếu hẹp `customer_id` + tên đã nói ở mục 2,
không đọc thêm gì từ hồ sơ. Khách không có tên trong hồ sơ hiển thị `<mã> - Không có`.

Danh sách mã lấy từ Customer Score Dataset, nên màn hình này vẫn dùng được khi lớp gợi ý
không sẵn sàng. Lựa chọn được giữ khi chuyển sang màn hình khác rồi quay lại trong cùng
phiên làm việc; tải lại URL hoặc nạp Snapshot có run ID khác sẽ bắt đầu lại từ trạng thái
chưa chọn khách.

Bảng đầu tiên gồm mười dòng, mỗi dòng là một giá trị đã publish:

| Nhãn | Lấy từ |
|---|---|
| Tên hiển thị | Customer Profile Sprint 1, chỉ trường tên |
| Mã khách hàng | `customer_id` |
| Nhóm khách hàng | Customer Score Dataset |
| Điểm khách hàng (thang 0–100) | Customer Score Dataset |
| Tổng doanh thu (USD) | Feature Dataset Sprint 1 |
| Số lần đặt phòng | Feature Dataset Sprint 1 |
| Lần đặt gần nhất | Feature Dataset Sprint 1 |
| Khách sạn yêu thích (mã · địa điểm) | Feature Dataset Sprint 1 |
| Gợi ý chính | Recommendation Dataset |
| Lý do gợi ý | Recommendation Dataset (`explanation`) |

### 3.1. Khi một giá trị không có

Nguyên tắc: **thiếu dữ liệu không bao giờ được hiển thị thành `0`.** Đây là cùng một
nguyên tắc mà khu Doanh thu ở màn hình Tổng quan đã áp dụng, nay áp cho từng khách.

| Tình huống trong artifact | Màn hình hiển thị |
|---|---|
| `total_revenue = 0` | `0 USD` |
| `total_revenue` không có hoặc không truy vết được | `Không xác định` |
| `booking_count = 0` | `0` |
| `booking_count` không có | `Không xác định` |
| `last_booking_date = null` | `Chưa có lần đặt hợp lệ` |
| `favorite_hotel_id = null` | `Chưa xác định` |
| Có `favorite_hotel_id`, `favorite_location = null` | `Mã khách sạn <id> · Địa điểm chưa xác định` |
| Có cả hai | `Mã khách sạn <id> · <địa điểm>` |
| Khách không có dòng nào trong Feature Dataset | Cả bốn dòng lấy từ Feature Dataset ở trên (doanh thu, số lần đặt, lần đặt gần nhất, khách sạn yêu thích theo mã và địa điểm) hiển thị `Không xác định` |

Hai dòng cuối đáng chú ý. `Chưa có lần đặt hợp lệ` nghĩa là artifact **có** trả lời và
câu trả lời là "không có lần đặt nào trong phạm vi hợp lệ". `Không xác định` nghĩa là
artifact **không** trả lời được — khách không có dòng feature, hoặc nguồn Sprint 1 không
truy vết được. Hai chuyện này khác nhau và không được gộp.

**Dashboard không hiển thị tên khách sạn.** Sprint 1 và contract v1 hiện chỉ bảo đảm
mã khách sạn và địa điểm; suy ra tên từ mã là việc Dashboard không có dữ liệu để làm.

### 3.2. Điểm và ba thành phần RFM

Dưới bảng là ba ô: **Gần đây (R)**, **Tần suất (F)**, **Chi tiêu (M)**.

Điểm khách hàng theo thang **0–100**. Ba thành phần R/F/M theo thang **1–5**. Chú thích
này nằm ngay dưới ba ô, vì nếu không nói thì con số `5` cạnh con số `83` không cho biết
hai thang khác nhau.

### 3.3. Khối "Quy tắc đã áp dụng"

Bốn dòng đầu là hai họ quy tắc đặt cạnh nhau, có chủ đích:

- **Mã quy tắc phân nhóm** và **Phiên bản quy tắc phân nhóm** — của Sprint 2, quyết định
  khách thuộc nhóm nào.
- **Mã quy tắc gợi ý** và **Phiên bản quy tắc gợi ý** — của Sprint 3, quyết định khách
  nhận gợi ý nào.

Hai artifact đặt tên trường giống nhau (`rule_id`, `rule_version`) nhưng nói về hai việc
khác nhau. Khi báo cáo hoặc trích dẫn, phải nói rõ đang nói về quy tắc nào.

Khi Customer Score Dataset có cờ phụ, Dashboard thêm dòng **Tín hiệu bổ sung** bằng ngôn
ngữ nghiệp vụ. Trong contract hiện tại, cờ `VIP` nghĩa là khách đồng thời thỏa điều kiện
VIP nhưng vẫn giữ nhóm chính đã được quy tắc ưu tiên quyết định. Vì vậy màn hình ghi
"Đồng thời thỏa điều kiện VIP; không thay đổi nhóm chính." Nếu không có cờ phụ, không
có dòng nào được hiển thị; Dashboard không đưa tên kỹ thuật `secondary_flags` ra màn
hình.

Nếu Score Dataset có `explanation` cho phần phân nhóm, nó hiện dưới nhãn
**Lý do phân nhóm** — khác với **Lý do gợi ý** ở bảng trên.

## 4. Bằng chứng áp dụng quy tắc

Phần này trả lời câu "vì sao khách này nhận gợi ý đó", bằng đúng những gì run đã ghi lại.
Có hai hình dạng, tùy khách đó khớp quy tắc hay dùng gợi ý dự phòng.

### 4.1. Khách khớp quy tắc

Bảng bốn cột, mỗi dòng là một điều kiện mà run ghi nhận đã khớp:

| Điều kiện | Giá trị yêu cầu | Giá trị thực tế | Kết quả |
|---|---|---|---|
| Nhóm khách hàng | VIP | VIP | Khớp |

Bảng này dựng **chỉ** từ `evidence.matched_conditions` đã publish. Dashboard không tự
đánh giá lại điều kiện nào và không thêm dòng nào. Nếu run ghi một trường mà tài liệu
chưa có nhãn tiếng Việt, cột "Điều kiện" hiển thị nguyên tên trường thay vì đoán.

### 4.2. Khách dùng gợi ý dự phòng

Với `SYSTEM_FALLBACK`, **không** có bảng "Khớp" — vì không có gì khớp cả. Thay vào đó:

- **Gợi ý dự phòng** — `SYSTEM_FALLBACK`.
- **Lý do fallback** — câu lý do đã publish trong `evidence.detail`.
- **Feature thiếu** — chỉ hiện khi artifact có ghi.

Thuật ngữ dùng chung cho cả hai trường hợp là **"Bằng chứng áp dụng quy tắc"**. Không
dùng "Bằng chứng khớp quy tắc", vì với fallback thì không có gì khớp và cách gọi đó sẽ
khẳng định một điều artifact không nói.

Gợi ý dự phòng là kết quả **hợp lệ đã được publish**, không phải chỗ trống và không phải
lỗi. Nó có nghĩa: với bộ quy tắc của lần chạy đó, không quy tắc nào đủ điều kiện cho
khách này.

## 5. Bộ quy tắc đã dùng cho lần chạy

Màn hình Kết quả gợi ý mở đầu bằng một khối **chỉ đọc** gồm bốn dòng:

| Dòng | Nghĩa |
|---|---|
| Recommendation Dataset run ID | Lần chạy đang được phục vụ |
| Phiên bản quy tắc gợi ý (`rule_version`) | Phiên bản bộ quy tắc của lần chạy đó |
| `ruleset_checksum` | Vân tay của đúng bộ quy tắc đã tạo ra lần chạy đó |
| Trạng thái run | Trạng thái pipeline đã ghi cho lần chạy |

Bốn giá trị này lấy từ `recommendation_dataset_result.json` của **chính run đang phục
vụ**. Dashboard **không** đọc file `rule.yaml` hiện tại, và điều đó là có chủ đích: file
quy tắc trên đĩa có thể đã bị sửa hoặc thay hẳn sau khi run được publish, nên nó không
trả lời được câu "bộ quy tắc nào đã tạo ra những dòng dữ liệu này".

Vì vậy Dashboard **không có** nút "Tải lại quy tắc". Nút duy nhất là **Làm mới dữ liệu
đã publish**: nó đọc lại published pointer, kiểm cache và chỉ tải lại artifact khi pointer hoặc
digest đổi; nó không đọc quy tắc.

Màn hình này tên là **Kết quả gợi ý**, không phải màn hình quản trị quy tắc: không sửa,
không bật/tắt và không nạp lại quy tắc từ đây. Tên gọi là có chủ đích — màn hình trả lời
ba câu hỏi (bộ quy tắc nào đã tạo run, kết quả phân bố ra sao, run đối soát thế nào), nên
gọi nó là "Phân bố gợi ý" thì thiếu, mà gọi là "Quy tắc" thì thừa: người đọc sẽ tưởng
mình sửa được quy tắc ở đây.

Ba khối bên trong giữ tên chính xác của từng phần:

| Khối | Nội dung |
|---|---|
| **Bộ quy tắc đã dùng cho lần chạy** | Bốn dòng provenance ở trên |
| **Phân bố gợi ý** | Số khách theo từng gợi ý, và bảng theo nhóm khách hàng x quy tắc |
| **Chỉ số của run** | Các counter đối soát, xem mục 8 |

## 6. Trạng thái khi dữ liệu thiếu

Hai lớp dữ liệu được đối xử khác nhau, có chủ đích.

**Customer Score Dataset là bắt buộc.** Nếu nó chưa sẵn sàng hoặc hỏng, Dashboard dừng
hẳn và báo lỗi. Không có màn hình nào hiển thị, vì mọi thứ đều đứng trên nó.

**Recommendation Dataset thì suy giảm cục bộ.** Nếu nó thiếu hoặc hỏng, các phần
Sprint 2 trong màn hình Tổng quan — Segment Distribution, Revenue by Segment và VIP List
— vẫn chạy bình thường; chỉ phần gợi ý bị tắt kèm thông báo nêu rõ lý do.
Ba trạng thái:

| Trạng thái | Nghĩa | Dashboard làm gì |
|---|---|---|
| `READY` | Dataset hợp lệ và khớp lineage với snapshot đang xem | Hiển thị đầy đủ |
| `NOT_READY` | Chưa cấu hình `RECOMMENDATION_DATASET_RUN_ID`, hoặc artifact chưa được publish | Ẩn phần gợi ý, báo chưa sẵn sàng |
| `CORRUPT` | Artifact có tồn tại nhưng nội dung, checksum hoặc lineage không nhất quán | Ẩn phần gợi ý, báo không dùng được |

Khi không phải `READY`, Dashboard **không** hiển thị gợi ý của lần chạy trước.
Mỗi lần làm mới đều đọc lại từ đĩa, nên không có dữ liệu cũ nào được giữ lại để hiện ra.

Ở màn hình Chi tiết khách hàng, phần thông tin khách và điểm vẫn hiển thị đầy đủ trong
mọi trường hợp trên; hai ô "Gợi ý chính" và "Lý do gợi ý" hiển thị
`Không có gợi ý đã publish`.

Một khách cũng có thể không có gợi ý dù dataset vẫn `READY` — khách đó bị quarantine hoặc
không có dòng trong run này. Dashboard nói rõ điều đó cho riêng khách đó, chứ không suy ra
một gợi ý thay thế.

## 7. Kiểm tra trước khi hiển thị gợi ý

Trước khi coi lớp Recommendation là `READY`, Dashboard dùng đúng bộ kiểm tra mà API v1
dùng, không tự viết bộ thứ hai:

- report có `status: COMPLETE`;
- run ID, đường dẫn dataset và checksum khớp nhau;
- `source_run_id` và `score_dataset_run_id` của recommendation khớp snapshot đang xem;
- `as_of_date` và `data_version` thống nhất giữa Sprint 1, Sprint 2 và Sprint 3;
- `rule_version` nhất quán giữa report và các dòng dữ liệu;
- mỗi dòng gợi ý có dòng score tương ứng, và nhóm khách hàng của hai bên giống nhau.

Sai bất kỳ điều nào ở trên là `CORRUPT`. Dashboard và API v1 vì thế chấp nhận hoặc từ
chối cùng một artifact, không có chuyện một bên hiển thị còn bên kia báo lỗi.

**Quy ước vận hành: artifact của một run ID là bất biến.** Muốn đổi dữ liệu thì publish
run mới, không ghi đè tại chỗ. Một lần đọc snapshot mở cùng một file nhiều lần — doanh
năm trường Feature Dataset và tên hiển thị đọc artifact Sprint 1, cổng kiểm gợi ý đọc lại
cả Sprint 1 lẫn Score — nên nếu có ai ghi đè giữa chừng, màn hình sẽ trộn hai lần publish
mà mỗi nửa đều hợp lệ. Dashboard chống việc này bằng cách lấy digest của toàn bộ artifact
trước lần đọc đầu và so lại sau lần đọc cuối; lệch thì từ chối hiển thị và yêu cầu làm
mới. Đây là cơ chế **cưỡng chế** quy ước trên, không thay thế được nó.

## 8. Chỉ số của run — hiển thị nguyên văn

Khối **Chỉ số của run** trên màn hình Kết quả gợi ý lấy thẳng từ report của run:
`input_valid_count`, `output_count`, `quarantined_count`, `input_partition_balanced`,
`fallback_invariant`, `churn_or_inactive_missing_recency_count`.

Dashboard **không** đặt ngưỡng, không tô màu và không diễn giải lại các giá trị này.
Một chỉ số vắng mặt hiển thị `n/a` chứ không phải `0` — không có dữ liệu và bằng không
là hai chuyện khác nhau.

## 9. Danh tính và dữ liệu cá nhân

Dashboard chỉ hiển thị `customer_id` và tên hiển thị. Không có email, số điện thoại,
ngày sinh, giới tính, quốc tịch hay thời điểm tạo/cập nhật hồ sơ — những trường này
không được đưa vào dữ liệu của Dashboard ngay từ tầng đọc, nên chúng không thể
xuất hiện trên giao diện.

Năm trường Feature Dataset ở màn hình Chi tiết khách hàng cũng là một phép chiếu hẹp
như vậy — doanh thu, số lần đặt, lần đặt gần nhất, mã khách sạn hay đặt nhất và địa điểm
của khách sạn đó. Phần còn lại của Feature Dataset không đi vào Dashboard.

Nếu hồ sơ khách không có tên, Dashboard hiển thị `Không có` và vẫn cho xem phần điểm và
gợi ý. Đây là điểm **khác có chủ đích** với API v1: API coi hồ sơ thiếu tên là
artifact lỗi vì nó phải bảo đảm contract cho consumer, còn Dashboard là công cụ quan sát
nên mất tên không đáng để mất cả màn hình. Hai hành vi này không nên được "sửa cho nhất
quán".

Khi báo lỗi, gửi `customer_id` và các run ID. Không chụp màn hình kèm dữ liệu khách hàng
thật.

## 10. Chạy local

```bash
export SCORE_DATASET_RUN_ID="<run id cua Customer Score Dataset>"
export RECOMMENDATION_DATASET_RUN_ID="<run id cua Recommendation Dataset>"
streamlit run src/customer_intelligence/dashboard/app.py
```

```powershell
$env:SCORE_DATASET_RUN_ID = "<run id cua Customer Score Dataset>"
$env:RECOMMENDATION_DATASET_RUN_ID = "<run id cua Recommendation Dataset>"
streamlit run src/customer_intelligence/dashboard/app.py
```

Hai biến này cũng đặt được trong `.env`. `RECOMMENDATION_DATASET_RUN_ID` là biến đã có
từ API v1; Dashboard dùng lại đúng biến đó, không có biến riêng.

**Làm mới:** bấm nút `Làm mới dữ liệu đã publish` ở góc trên bên phải, cạnh tiêu đề
trang. Nút này đọc lại cấu hình và toàn bộ artifact từ đĩa. Đổi run ID trong `.env` rồi
bấm làm mới là đủ, không cần khởi động lại. Dashboard không tự động làm mới theo chu kỳ.

## 11. Demo 4 — đổi bộ quy tắc và thấy Dashboard đổi theo

Kịch bản này chứng minh một điều: **đổi quy tắc thì phải chạy lại pipeline**, Dashboard
không tự đọc quy tắc mới. Nó chưa được chạy trong phạm vi task này; phần dưới là runbook
để người thực hiện demo làm theo.

1. **Chuẩn bị bộ quy tắc hợp lệ đã được duyệt.** Từ bộ quy tắc đang chạy, đổi mapping
   hoặc `title` của **một** quy tắc hiện đang hợp lệ. Ví dụ: đổi `title` của
   `REC-VIP-001`, hoặc trỏ `REC-HIGH-VALUE-001` sang một `recommendation.code` khác.
2. **Tăng `version` theo rule contract.** Bộ quy tắc mới phải mang `version` mới; đây là
   yêu cầu của contract, không phải tùy chọn.
3. **Chạy Recommendation Pipeline với bộ quy tắc mới** để publish một Recommendation
   Dataset run mới. Run cũ giữ nguyên, không bị ghi đè.
4. **Cấu hình `RECOMMENDATION_DATASET_RUN_ID`** trỏ sang run mới.
5. **Bấm `Làm mới dữ liệu đã publish`.**
6. **Đối chiếu bốn thứ** giữa trước và sau: `rule_version` và `ruleset_checksum` ở khối
   *Bộ quy tắc đã dùng cho lần chạy*, gợi ý của một khách mẫu ở màn hình Chi tiết khách
   hàng, và bảng phân bố gợi ý.

Nếu chỉ sửa file quy tắc mà bỏ qua bước 3 và 4, Dashboard sẽ vẫn hiển thị đúng run cũ —
đó là hành vi đúng, không phải lỗi. Khối provenance ở mục 5 tồn tại chính để tình huống
này nhìn thấy được ngay.

**Không dùng `REC-NEW-001` / nhóm New Customer làm ví dụ đổi quy tắc.** Contract đang
active loại New Customer khỏi danh sách persona được phục vụ, vì còn thiếu định nghĩa
lifecycle và timezone semantics. Khách New Customer trong bản demo hiện tại nhận
`SYSTEM_FALLBACK`, và điều đó là đúng thiết kế — lấy nhóm này ra làm demo sẽ chứng minh
nhầm chuyện.

## 12. Giới hạn hiện tại

### 12.1. Môi trường đang chạy

Bản đang phục vụ chạy trên **AWS EC2**, dựng bằng `docker-compose.production.yml`: container
API, container Dashboard (cùng một image) và Caddy làm reverse proxy trên hostname công khai
`customer-intelligence.duckdns.org`. Bản demo cũ trên Render là **lịch sử Sprint 2**, không còn
là môi trường hiện hành; mọi mô tả Render trong tài liệu Sprint 2 chỉ đọc như hồ sơ demo cũ.

- **Dashboard nằm ở gốc hostname**, API nằm dưới `/v1` và `/api`. Caddy route `/v1/*` và
  `/api/*` sang API, còn **catch-all sang Dashboard**. Hệ quả cần biết khi kiểm tra:
  `https://<hostname>/health` **chạm Dashboard**, không chạm API, nên có thể trả `200` trong
  khi API đã chết. Health của API là **`/api/health`**; health của Dashboard là
  `/_stcore/health`.
- **Cấu hình run ID và artifact store nằm trong file env trên máy chủ** (`.env.dashboard`),
  không có trong repo. Muốn biết Dashboard đang phục vụ snapshot nào thì đọc khối provenance
  trên sidebar, đừng suy từ repo.

### 12.2. Giới hạn thật của bản production

- **Dữ liệu không còn là fixture synthetic.** Snapshot đang phục vụ là artifact đã publish của
  một lần chạy pipeline thật. Receipt Gate 4 gần nhất
  (`docs/ops/evidence/hosted-smoke-20260826T051104Z/`) ghi **đúng ba trường** snapshot:
  `as_of_date = 2026-08-26`, `data_version = sprint1`, `rule_version = 1.0`. Cả ba đều có trên
  sidebar, nên đối chiếu được trực tiếp ba trường đó.
- **Receipt Gate 4 không ghi `source_run_id`**, nên không dùng nó để xác minh lineage Sprint 1.
  Muốn biết snapshot đang phục vụ dựa trên source run nào thì đọc một trong hai nguồn có ghi
  thật: **pointer đã publish** `published/current.json` trong artifact store — nó nêu
  `source_run_id`, `score_dataset_run_id`, `recommendation_dataset_run_id` cùng digest của từng
  artifact, và cần quyền đọc bucket; hoặc **report của chính run đó** (Score Dataset và
  Recommendation Dataset đều ghi `source_run_id` của mình). Sidebar cũng hiển thị
  `source_run_id (Sprint 1)` để so với hai nguồn trên.
- **Con số vẫn chưa dùng làm kết luận kinh doanh chính thức.** Lý do đã đổi: không phải vì dữ
  liệu là giả, mà vì contract v1 và pipeline chưa được Team C nghiệm thu, và mục 9 vẫn còn các
  hạn chế về danh tính. Đây là dữ liệu thật của một run chưa được nghiệm thu, không phải số
  demo.
- **Receipt Gate 4 kiểm API, không kiểm Dashboard.** Nó chứng minh ba route v1 và `/api/health`
  trả `200` qua hostname công khai. **Chưa có receipt nào** kiểm Dashboard trên hostname công
  khai, nên đừng trích Gate 4 làm bằng chứng Dashboard đang phục vụ đúng. Receipt cũng tự ghi
  rõ nó **không** phải Team C acceptance evidence.
- **Một EC2 duy nhất, mỗi service một container, không replica, không failover, không SLA.**
  Compose đặt `restart: unless-stopped`, nên container chết sẽ được dựng lại, còn mất instance
  là mất cả API lẫn Dashboard. Không có cold start kiểu Render Free; lần tải đầu sau khi
  container được dựng lại đọc lại pointer và kiểm cache, còn artifact chỉ tải lại khi pointer
  hoặc digest đổi.
- **Dashboard không tự làm mới.** Sau khi publish snapshot mới, phải bấm `Làm mới dữ liệu đã
  publish` (mục 10) hoặc dựng lại container; nếu không, màn hình vẫn phục vụ snapshot cũ — đúng
  thiết kế, xem mục 5.

### 12.3. Giới hạn phạm vi v1

- **Chưa có màn hình Data Quality riêng.** Các chỉ số ở mục 8 là những gì hiện có.
- **Chưa có hệ cảnh báo theo ngưỡng**, chưa có màu đỏ/vàng, chưa có thông báo qua
  Slack hay email, chưa có monitoring tự động. Những thứ này cần Lead chốt chủ sở hữu,
  ngưỡng và quy trình xử lý trước khi xây.
- **Tuổi snapshot hiển thị dạng dữ kiện**, không kèm phán xét: sidebar cho `as_of_date`
  và thời điểm làm mới để người đọc tự đánh giá, vì chưa có ngưỡng "cũ" nào được duyệt.
- **Chỉ hiển thị gợi ý `rank = 1`.** Contract v1 mỗi khách một gợi ý chính; khi contract
  mở cho nhiều gợi ý thì màn hình Chi tiết khách hàng phải sửa theo.
- `S3-ANL-04` chưa được đánh dấu hoàn thành: nó phụ thuộc `S3-DATA-02`, task này còn ở
  trạng thái `BACKLOG` trong tracker và cần Lead xử lý trước.

## 13. Đối chiếu Dataset, API và Dashboard

Có một phép đối chiếu tự động chứng minh ba nơi đọc cùng một dữ liệu: Recommendation
Dataset, API v1 và Dashboard phải khớp nhau trên `recommendation_code`,
`recommendation_title`, `rank`, `rule_id`, `rule_version`, `segment`, evidence,
explanation, `as_of_date` và `data_version` cho **mọi** khách có dòng đã publish.

Tên hiển thị cố ý **không** nằm trong danh sách đối chiếu: Recommendation Dataset không
mang thông tin danh tính, và như mục 9 đã nêu, API với Dashboard có hành vi khác nhau khi
hồ sơ thiếu tên.

Chạy đối chiếu:

```bash
python -m customer_intelligence.reconciliation.runner_v1 \
  --workspace-dir data/reconciliation_fixture \
  --recommendation-run-id <recommendation_run_id>
```

Bỏ `--recommendation-run-id` thì lệnh dùng `RECOMMENDATION_DATASET_RUN_ID` trong môi
trường. Kết quả ghi ra:

```text
reports/sprint3/<recommendation_run_id>/reconciliation_v1_report.json
```

Mã thoát: `0` khi ba nơi khớp nhau, `1` khi phát hiện chênh lệch, `2` khi không chạy
được (thiếu manifest, thiếu run ID, hoặc Score Dataset không dùng được). Lệnh gọi API
trong tiến trình, không cần chạy server và không gọi ra mạng.
