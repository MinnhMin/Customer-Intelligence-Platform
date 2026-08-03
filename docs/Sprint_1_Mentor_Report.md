**Customer 360 Foundation**

Mentor Report \| Team B - Customer Intelligence Platform

<table>
<thead>
<tr class="header">
<th><p><strong>MỤC TIÊU</strong></p>
<p>Tạo nền dữ liệu Customer 360 có thể giải thích và tái lập cho Sprint 2.</p></th>
<th><p><strong>KẾT QUẢ</strong></p>
<p>Customer Profile, Feature Dataset và Data Quality Report.</p></th>
</tr>
</thead>
<tbody>
<tr class="odd">
<td><p><strong>KIỂM CHỨNG NỘI BỘ</strong></p>
<p>15/15 task P0/P1 DONE<br />
17/17 metric cases<br />
80 passed</p></td>
<td><p><strong>GIỚI HẠN</strong></p>
<p>Chưa smoke test Team A live hoặc đối soát dữ liệu production.</p></td>
</tr>
</tbody>
</table>

# Tổng quan Customer 360

## 1. Bối cảnh bài toán hotel/travel

User đặt phòng hoặc sử dụng dịch vụ trên web/app. Hành vi đó tạo ra thông tin
khách hàng, booking, khách sạn và giao dịch thanh toán. Team A lưu trữ dữ liệu
nguồn; Team B nhận dữ liệu qua API và hợp nhất thành góc nhìn Customer 360;
Team C sử dụng các output đó để phân tích và phục vụ khách hàng.

Customer 360 trong Sprint 1 không phải một ứng dụng booking mới. Đây là lớp
dữ liệu giúp trả lời: **khách hàng là ai**, **khách hàng đã làm gì** và
**dữ liệu có đáng tin không**.

## 2. Customer 360 làm nhiệm vụ gì?

Luồng trách nhiệm giữa các team:

- **Team A** sở hữu dữ liệu nguồn từ hành vi user trên web/app và cung cấp
  Customer, Hotel, Booking và Transaction qua API/Data Lake.
- **Team B** ingest dữ liệu theo snapshot, chuẩn hóa định danh, tạo Customer
  Profile, tính các feature hành vi và phát hành Data Quality Report.
- **Team C** sử dụng các feature đã có `customer_id`, `as_of_date`,
  `data_version` và `run_id` để xây Customer Score, Segmentation,
  Recommendation và phục vụ AI Concierge.

Sprint 1 xây nền tảng **Customer 360**: Customer Profile, Customer Feature
Dataset, Data Quality và metadata truy vết. RFM/Customer Tier là phần bonus
experimental; các bài toán Customer Score, Segmentation, Recommendation và
AI Concierge thuộc Sprint 2, chưa phải production output của Sprint 1.

## 3. Luồng dữ liệu giữa các team

```text
User
  -> Web/App đặt phòng hoặc sử dụng dịch vụ
  -> Team A Data Lake + APIs
  -> Team B Ingestion + Raw Snapshot
  -> Customer 360
     - Canonical Customer Profile
     - Behavioral Feature Dataset
     - Data Quality Report
  -> Segment / Score / Recommendation
  -> Team C AI Concierge
  -> Trải nghiệm cá nhân hóa cho User
```

| Lớp | Vai trò | Output chính |
|---|---|---|
| User/Web/App | Phát sinh profile, booking và transaction behavior. | Event và record nghiệp vụ. |
| Team A | Lưu trữ dữ liệu nguồn và cung cấp contract-backed API. | Customer, Hotel, Booking, Transaction. |
| Team B ingestion | Gọi API, giữ raw payload, snapshot, manifest và checksum. | `run_id`, raw snapshot. |
| Customer 360 | Chuẩn hóa identity và tính metric/feature có giải thích. | Customer Profile, Feature Dataset, DQ Report. |
| Bài toán sử dụng output | Dùng feature cho phân tích và cá nhân hóa. | Customer Score, Segmentation, Recommendation, AI Concierge. |

**Ranh giới:** Team B chỉ đọc Team A qua API theo contract; không truy cập
trực tiếp database Team A. Sprint 1 đã kiểm chứng flow bằng contract-backed
mock, chưa chứng minh availability, latency hoặc runtime behavior của Team A
live.

## 4. Demo các output của Customer 360

Demo dùng một flow dữ liệu với bốn artifact. Ba artifact đầu là output đã
được kiểm chứng trong Sprint 1; artifact thứ tư minh họa cách dữ liệu có thể
được sử dụng ở Sprint 2.

### 4.1. Customer Profile

Customer `1` sau khi được chuẩn hóa trong Customer Dataset:

```json
{
  "customer_id": 1,
  "name": "Nguyen Van A",
  "email": "nguyen.van.a@seed.internal",
  "phone": "0910000001",
  "gender": "male",
  "birthday": "1990-05-12",
  "nationality": "Vietnamese"
}
```

`customer_id` là canonical identity. Email và phone chỉ hỗ trợ kiểm tra
collision, không được giả định là khóa duy nhất.

### 4.2. Customer Feature Dataset

Feature row tương ứng với cùng `customer_id` và cùng snapshot:

```json
{
  "customer_id": 1,
  "booking_count": 1,
  "total_revenue": "170.00",
  "avg_spending": "85.00",
  "first_booking_date": "2026-07-01",
  "last_booking_date": "2026-07-01",
  "days_since_last_booking": 22,
  "favorite_hotel_id": 99999,
  "favorite_location": null
}
```

Customer Profile và Feature Dataset là hai dataset riêng nhưng nối bằng
`customer_id`; `as_of_date`, `data_version` và `run_id` giúp truy vết snapshot.

### 4.3. Data Quality Report

Trong cùng run, report có status `COMPLETE`, output row count bằng `5` cho cả
hai dataset và ghi nhận:

- `orphan_booking_hotel`: booking tham chiếu hotel không tồn tại.
- `favorite_hotel_unmapped`: giữ `favorite_hotel_id=99999` nhưng đặt
  `favorite_location=null`.
- `null_gender`: accepted audit event cho customer `5`, không phải lỗi dữ liệu.

Booking orphan Hotel vẫn được giữ trong metric scope; pipeline không âm thầm
bỏ record và cũng không tự đoán location. Chi tiết count/example/action/reason
ở `docs/sprint1/toan/data_quality_report.md` và integration evidence.

### 4.4. Ví dụ sử dụng cho Customer Score

Feature Dataset có thể được mở rộng cho RFM rồi chuyển tiếp cho Customer Score
hoặc Segmentation:

```text
Feature Dataset
  -> recency_days / frequency_cnt / monetary_amt
  -> R5F3M3
  -> rfm_sum = 11
  -> customer_tier = Gold
```

Đây là **experimental preview** trên fixture, không phải kết quả production.
Ngưỡng Gold/Silver/Bronze chưa được Lead phê duyệt và phải chạy lại trên dữ
liệu Team A thật trước khi sử dụng cho chiến dịch. Recommendation và AI
Concierge là các bài toán sử dụng dữ liệu ở Sprint 2, chưa được validate trong
Sprint 1.

## 5. Phạm vi đã kiểm chứng

| Hạng mục | Trạng thái | Bằng chứng hoặc giới hạn |
|---|---|---|
| API envelope và record contract | Đã validate bằng mock/test | Contract fixture và Pydantic contract tests. |
| Customer Profile và identity rules | Đã validate | Unit tests cho normalization, duplicate, conflict và collision. |
| Feature Dataset và business metrics | Đã validate | Metric verification cases và integration pipeline. |
| DQ Report, audit và quarantine | Đã validate | Acceptance E2E với issue examples và action/reason. |
| Snapshot, checksum và reproducibility | Đã validate | Integration reproducibility test. |
| Team A live API | Chưa validate | Chưa có base URL môi trường tích hợp để smoke test. |
| Production data distribution | Chưa validate | Fixture nhỏ, chưa dùng để chốt threshold. |
| RFM/Customer Tier | Experimental | Bonus Sprint 1, chạy trên 20 customer fixture, chưa được Lead phê duyệt. |
| Customer Score/Segmentation/Recommendation/AI Concierge | Sprint 2 | Chưa production integration. |

# Luồng năm Epic

<table>
<tbody>
<tr class="odd">
<td><strong>EPIC 1<br />
HIỂU DỮ LIỆU</strong></td>
<td><strong>→</strong></td>
<td><strong>EPIC 2<br />
CUSTOMER MODEL</strong></td>
<td><strong>→</strong></td>
<td><strong>EPIC 3<br />
BUSINESS METRICS</strong></td>
<td><strong>→</strong></td>
<td><strong>EPIC 4<br />
FEATURE DATASET</strong></td>
<td><strong>→</strong></td>
<td><strong>EPIC 5<br />
DOCUMENTATION</strong></td>
</tr>
</tbody>
</table>

Data Quality và kiểm thử đầu-cuối là Quality Gate xuyên suốt năm Epic,
không phải một Epic độc lập.

# Kiến trúc Sprint 1

Năm lớp dưới đây mô tả đường đi của dữ liệu; nó khác với Luồng Epic, vốn
mô tả thứ tự công việc của nhóm.

<table>
<tbody>
<tr class="odd">
<td><strong>TEAM A<br />
APIs</strong></td>
<td><strong>→</strong></td>
<td><strong>INGESTION<br />
&amp; SNAPSHOT</strong></td>
<td><strong>→</strong></td>
<td><strong>VALIDATE /<br />
IDENTITY / METRICS</strong></td>
<td><strong>→</strong></td>
<td><strong>DATASETS<br />
&amp; DQ REPORT</strong></td>
<td><strong>→</strong></td>
<td><strong>SPRINT 2<br />
CONSUMER</strong></td>
</tr>
</tbody>
</table>

| **Lớp**                         | **Trách nhiệm**                                                                                 | **Artifact chính**                                  |
|---------------------------------|-------------------------------------------------------------------------------------------------|-----------------------------------------------------|
| Team A APIs                     | Cung cấp Customer, Hotel, Booking và Transaction qua HTTP API.                                  | API response theo contract.                         |
| Ingestion & Raw Snapshot        | Gọi bốn API, giữ payload gốc, thời điểm fetch và checksum.                                      | Raw snapshot, manifest.json, run\_id.               |
| Validation / Identity / Metrics | Validate record, canonicalize customer, kiểm tra reference và tính feature theo Business Rules. | Canonical profile, audit event, metric values.      |
| Dataset & Data Quality Output   | Xuất dữ liệu dùng được và report minh bạch các vấn đề dữ liệu.                                  | Customer Dataset, Feature Dataset, DQ Report.       |
| Sprint 2 Consumer               | Dùng output cùng metadata để segmentation, score và insight.                                    | customer\_id, as\_of\_date, data\_version, run\_id. |

**Ranh giới kiến trúc:** Team B chỉ đọc Team A qua API, không truy cập
database Team A. Kiến trúc đã được kiểm chứng với contract-backed mock;
backend Team A live chưa được smoke test.

# Epic 1: Hiểu dữ liệu

**Mục tiêu:** Hiểu chính xác dữ liệu Team A cung cấp trước khi thiết kế
model hoặc tính metric.

-   Phân tích API Customer, Booking, Hotel và Transaction cùng response
    envelope.

-   Đọc Data Dictionary, kiểu dữ liệu, field nullable và trạng thái
    nghiệp vụ.

-   Xác định quan hệ Customer -&gt; Booking -&gt; Hotel và Booking -&gt;
    Transaction.

-   Xác nhận Team B chỉ đọc API, không truy cập trực tiếp database
    Team A.

| **Đối tượng** | **Dữ liệu dùng**                                              | **Quyết định**                                                           |
|---------------|---------------------------------------------------------------|--------------------------------------------------------------------------|
| Customer      | id, profile, email/phone, created\_at, updated\_at            | id là canonical ID; email/phone không được giả định unique.              |
| Booking       | customer\_id, hotel\_id, booking\_date, status, total\_amount | Liên kết customer với hotel; total\_amount không là nguồn revenue chính. |
| Hotel         | id, name, city                                                | Ánh xạ favorite\_location; Hotel thiếu không làm mất booking metric.     |
| Transaction   | booking\_id, amount, currency, status, created\_at            | Nguồn revenue khi paid, USD và hợp lệ theo cutoff.                       |

**Cách ingest:** Contract trả envelope success/message/data. Pipeline
validate envelope theo batch, nhưng validate từng record riêng để một
record lỗi không làm mất toàn bộ danh sách hợp lệ.

**Kết quả bàn giao:** Tài liệu API/Data Dictionary mô tả endpoint,
field, khóa identity ứng viên, quan hệ và các điểm cần Team A xác nhận:
base URL/version, timezone, pagination, uniqueness và ý nghĩa decimal âm
hoặc promotion\_id.

**Liên kết tiếp theo:** Contract và quan hệ dữ liệu là đầu vào để Epic 2
định nghĩa Customer Profile canonical.

# Epic 2: Customer Model

**Mục tiêu:** Tạo một cách đọc nhất quán cho câu hỏi: khách hàng là ai?

-   Thiết kế Customer Profile gồm customer\_id, name, email, phone,
    gender, birthday, nationality và timestamps nguồn.

-   Chốt customer\_id là identity canonical; email/phone chỉ hỗ trợ phát
    hiện collision.

-   Chuẩn hóa email/phone; xử lý duplicate, conflict và invalid field
    theo Business Rules.

-   Review tính nhất quán giữa Customer Model và Feature Dataset
    Contract.

| **Bước**                  | **Cách xử lý**                                                                           |
|---------------------------|------------------------------------------------------------------------------------------|
| Chọn canonical            | Nhóm theo customer\_id, chọn cohort updated\_at mới nhất khi không mâu thuẫn.            |
| Chuẩn hóa                 | Email trim/lowercase; phone bỏ ký tự định dạng, đổi prefix 00 thành +.                   |
| Invalid contact           | Giữ giá trị hợp lệ gần nhất; không có thì output null cho field đó.                      |
| Conflict latest timestamp | Quarantine toàn bộ nhóm vì không có cơ sở chọn record đúng.                              |
| Cross-ID collision        | Không merge; giữ hai profile, ghi identity\_collision và ngừng matching bằng contact đó. |

**Kết quả bàn giao:** Customer Dataset có một canonical profile cho mỗi
customer được chấp nhận. Gender/birthday/nationality được chấp nhận null
theo contract; invalid email/phone không làm mất customer khi
customer\_id hợp lệ.

**Kiểm chứng:** Review Customer Model/Feature Contract đã pass. Test
identity bao phủ duplicate, same-timestamp conflict, collision, fallback
email/phone và record quarantine.

**Liên kết tiếp theo:** Customer Profile cung cấp customer\_id và grain
để Epic 3 gán metric đúng customer.

# Epic 3: Business Metrics

**Mục tiêu:** Định nghĩa metric theo Business Rules rõ ràng, không để
công thức chỉ tồn tại trong source code.

-   Định nghĩa Booking Count, Total Revenue, First/Last Booking Date và
    Favorite Hotel.

-   Chốt as\_of\_date, cutoff timezone UTC+07:00 và cách xử lý
    null/default.

-   Chốt nguồn revenue là paid USD Transaction hợp lệ, không phải
    Booking.total\_amount.

-   Chốt tie-break Favorite Hotel: hòa chọn MIN(hotel\_id).

| **Nhóm metric**              | **Scope và công thức**                                                                                            |
|------------------------------|-------------------------------------------------------------------------------------------------------------------|
| Booking Count / First / Last | confirmed/completed và booking\_date &lt;= as\_of\_date; COUNT DISTINCT booking.id, sau đó MIN/MAX booking\_date. |
| Favorite Hotel               | completed và booking\_date &lt;= as\_of\_date; count DISTINCT booking.id lớn nhất, hòa chọn ID nhỏ nhất.          |
| Total Revenue                | SUM amount của paid USD Transaction trước cutoff, amount không âm, có Booking cha tồn tại và không cancelled.     |
| Average Spending             | total\_revenue / COUNT DISTINCT booking\_id có paid transaction hợp lệ; ROUND\_HALF\_UP hai chữ số.               |
| Recency                      | as\_of\_date - last\_booking\_date; không có last booking thì null.                                               |

**Mốc thời gian:** as\_of\_date là ngày chốt snapshot. Booking dùng
date; Transaction dùng cutoff 00:00 UTC+07:00 ngày kế tiếp vì
Transaction có datetime.

**Điểm cần diễn giải đúng:** booking\_count = 0 không đồng nghĩa
customer chưa từng đặt phòng: booking tương lai đã thanh toán có thể tạo
revenue theo Paid Transaction Scope.

**Kết quả và liên kết:** Business Definition là nguồn chuẩn cho scope,
công thức, đơn vị, edge case và Data Quality decision; đây là contract
để Epic 4 sinh Feature Dataset.

# Epic 4: Feature Dataset

**Mục tiêu:** Sinh bảng feature dẫn xuất để Sprint 2 dùng cho
segmentation và analytics.

-   Sinh một Feature Dataset row cho mỗi customer\_id, as\_of\_date.

-   Tính booking\_count, total\_revenue, avg\_spending, first/last
    booking date, days\_since\_last\_booking, favorite hotel/location.

-   Giữ customer\_id, as\_of\_date và data\_version để truy vết output.

-   Lưu raw snapshot, manifest và checksum input/output theo từng
    run\_id.

**Contract output:** Logical key là (customer\_id, as\_of\_date). Các
field gồm booking\_count, total\_revenue, avg\_spending,
first\_booking\_date, last\_booking\_date, days\_since\_last\_booking,
favorite\_hotel\_id, favorite\_location, as\_of\_date và data\_version.

| **Trạng thái dữ liệu**              | **Output**                                                                        |
|-------------------------------------|-----------------------------------------------------------------------------------|
| Không có booking/transaction hợp lệ | booking\_count = 0, total\_revenue = "0", metric không xác định = null.           |
| Có transaction hợp lệ tổng bằng 0   | total\_revenue = "0.00" để phân biệt với không có transaction hợp lệ.             |
| Hotel favorite không tồn tại        | Giữ favorite\_hotel\_id, đặt favorite\_location = null và ghi Data Quality Issue. |

**Khả năng tái lập:** Mỗi run lưu raw snapshot bốn API; manifest chứa
endpoint, fetch time, row count và SHA-256 input/output. Muốn đổi kết
quả phải đổi input/fixture rồi chạy lại, không sửa artifact trực tiếp.

**Liên kết tiếp theo:** Customer Dictionary và README giúp Sprint 2 dùng
đúng grain, scope và giới hạn của dataset.

# Epic 5: Documentation and Handoff

**Mục tiêu:** Để người khác có thể hiểu, chạy lại và dùng dataset mà
không cần giải thích bằng lời từ Team B.

-   Viết Customer Dictionary cho Customer Dataset và Feature Dataset.

-   Liên kết Business Definition của Epic 3 với schema và cách diễn giải
    output.

-   Viết README mô tả đầu vào API, lệnh chạy, artifact, rule quan trọng
    và giới hạn.

-   Chuẩn bị hướng dẫn bàn giao để Sprint 2 biết dataset nào được dùng
    và cần giữ metadata nào.

| **Tài liệu**                   | **Người đọc dùng để làm gì**                                                    |
|--------------------------------|---------------------------------------------------------------------------------|
| Customer Dictionary            | Phân biệt hai dataset, hiểu grain, field, type và null/default.                 |
| Business Definition            | Tra công thức, scope, cutoff, currency và edge case metric.                     |
| Identity Business Rules        | Hiểu canonical customer, duplicate, collision và quarantine.                    |
| Data Quality Report Definition | Hiểu issue count, example, action, reason và limitation.                        |
| README Handoff                 | Cài đặt, chạy lại pipeline, tìm artifact theo run\_id và biết phạm vi Sprint 1. |

**Cách dùng tài liệu:** Thứ tự đọc đề nghị cho Sprint 2: README -&gt;
Customer Dictionary -&gt; Business Definition -&gt; Data Quality Report
của run đang dùng.

**Kết quả bàn giao:** Sprint 2 nhận Customer Dataset, Customer Feature
Dataset và Data Quality Report của cùng run\_id; giữ as\_of\_date và
data\_version khi segmentation hoặc tính score.

# Quality Gate: Data Quality và kiểm thử đầu-cuối

<table>
<tbody>
<tr class="odd">
<td><strong>API<br />
RECORD</strong></td>
<td><strong>→</strong></td>
<td><strong>STRUCTURAL<br />
VALIDATION</strong></td>
<td><strong>→</strong></td>
<td><strong>NORMALIZE<br />
&amp; CHECK</strong></td>
<td><strong>→</strong></td>
<td><strong>KEEP /<br />
QUARANTINE</strong></td>
<td><strong>→</strong></td>
<td><strong>DQ<br />
REPORT</strong></td>
</tr>
</tbody>
</table>

Pipeline kiểm soát email/phone invalid, duplicate
Customer/Booking/Transaction, orphan Booking/Transaction, Transaction
non-USD/amount âm/không timezone và Transaction thuộc Booking cancelled.
Report ghi count, ví dụ, action và reason cho từng nhóm vấn đề.

| **Kiểm tra**                           | **Kết quả**     | **Ý nghĩa**                                                                      |
|----------------------------------------|-----------------|----------------------------------------------------------------------------------|
| Metric verification do Team B thiết kế | 17/17 case khớp | Kiểm tra Business Rules và trường hợp biên đã định nghĩa.                        |
| Toàn bộ test suite                     | 80 passed       | Bao phủ contract fixture, identity, quality checks, export, unit và integration. |
| E2E mock                               | Passed          | Kiểm tra bốn API -&gt; snapshot/manifest -&gt; datasets -&gt; report.            |
| Reproducibility                        | Passed          | Cùng input tạo snapshot, checksum và dataset giống nhau.                         |

Các kiểm tra này do Team B xây dựng và thực thi. Chúng là kiểm chứng nội
bộ về implementation; không phải xác nhận độc lập từ Team A live, dữ
liệu production hoặc reviewer bên ngoài Team B.

# Giới hạn và Sprint 2

| **Giới hạn**                    | **Tác động**                                                         | **Bước tiếp**                                                 |
|---------------------------------|----------------------------------------------------------------------|---------------------------------------------------------------|
| Chưa smoke test Team A live     | Chưa chứng minh availability, latency và behavior runtime Team A.    | Smoke test khi có base URL môi trường tích hợp.               |
| Chưa persist state giữa các run | Chưa phát hiện stale\_update cross-run.                              | Bổ sung canonical state khi có incremental ingest.            |
| Mock data nhỏ                   | Chưa đủ đặt segmentation threshold hoặc Customer Score đáng tin cậy. | Sprint 2 khảo sát dữ liệu thật trước khi chốt rule/threshold. |
| Hotel.city chỉ trim             | Biến thể địa danh chưa được gộp.                                     | Khảo sát city thật trước khi chuẩn hóa thêm.                  |

# Phụ lục: tài liệu tra cứu

| **Nội dung**                 | **Tài liệu**                                                    |
|------------------------------|-----------------------------------------------------------------|
| Sprint scope và task status  | BACKLOG/SPRINT\_1\_CUSTOMER\_360\_FOUNDATION.md                 |
| API/Data Dictionary Team A   | docs/sprint1/vuong020304/team\_a\_contract\_data\_dictionary.md |
| Customer/Feature schema      | docs/customer\_dictionary.md                                    |
| Business metric formula      | docs/sprint1/minh/business\_definition.md                       |
| Identity và duplicate policy | docs/sprint1/vuong020304/identity\_business\_rules.md           |
| Integration mock evidence    | docs/sprint1/vuong020304/sprint1\_integration\_evidence.md      |
