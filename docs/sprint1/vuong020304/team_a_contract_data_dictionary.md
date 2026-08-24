# S1-C360-01: Team A Contract và Data Dictionary

## Nguồn chính thức

- `team-b-api-contract/openapi.yaml`: chuyển đổi từ OpenAPI JSON của Team A, không đổi nội dung.
- `team-b-api-contract/mock-data/customers.json`
- `team-b-api-contract/mock-data/hotels.json`
- `team-b-api-contract/mock-data/bookings.json`
- `team-b-api-contract/mock-data/transactions.json`

Team B chỉ đọc dữ liệu qua API, không truy cập database Team A. Swagger không khai báo server/base URL; giá trị này do môi trường tích hợp cung cấp.

## Endpoint

Contract công bố 12 path và 17 operation. Bảng dưới liệt kê đầy đủ, kèm phạm vi sử dụng của Team B trong Sprint 1.

| Method | Endpoint | Schema response `data` | `422` | Team B Sprint 1 |
|---|---|---|---:|---|
| GET | `/health` | `dict[str, str]` | Không | Có thể dùng để kiểm tra kết nối; không phải nguồn dữ liệu |
| GET | `/customers` | `list[CustomerRead]` | Không | Có, nguồn chính |
| POST | `/customers` | `CustomerRead` | Có | Không dùng, chỉ đọc |
| GET | `/customers/{customer_id}` | `CustomerRead` | Có | Dự phòng, đối chiếu bản ghi lẻ |
| GET | `/hotels` | `list[HotelRead]` | Không | Có, nguồn chính |
| POST | `/hotels` | `HotelRead` | Có | Không dùng, chỉ đọc |
| GET | `/hotels/{hotel_id}` | `HotelRead` | Có | Dự phòng, đối chiếu bản ghi lẻ |
| GET | `/bookings` | `list[BookingRead]` | Không | Có, nguồn chính |
| POST | `/bookings` | `BookingRead` | Có | Không dùng, chỉ đọc |
| GET | `/bookings/{booking_id}` | `BookingRead` | Có | Dự phòng, đối chiếu bản ghi lẻ |
| PATCH | `/bookings/{booking_id}/status` | `BookingRead` | Có | Không dùng, thao tác ghi |
| GET | `/transactions` | `list[TransactionRead]` | Không | Có, nguồn chính |
| POST | `/transactions` | `TransactionRead` | Có | Không dùng, chỉ đọc |
| GET | `/transactions/{transaction_id}` | `TransactionRead` | Có | Dự phòng, đối chiếu bản ghi lẻ |
| GET | `/payment-methods` | `list[PaymentMethodRead]` | Không | Tham chiếu, xem ghi chú Payment Method |
| POST | `/payment-methods` | `PaymentMethodRead` | Có | Không dùng, chỉ đọc |
| GET | `/payment-methods/{payment_method_id}` | `PaymentMethodRead` | Có | Không dùng |

Tham số path (`customer_id`, `hotel_id`, `booking_id`, `transaction_id`, `payment_method_id`) đều là `integer` bắt buộc. Các list endpoint không có filter; Team B lấy toàn bộ danh sách rồi xử lý nội bộ.

**Phân trang: hiện trạng hybrid.** Bốn nguồn Sprint 1 không còn cùng một dạng response, nên
tách rõ:

| Endpoint nguồn | Query pagination trong contract | Khối `pagination` trong response | Team B đọc thế nào |
|---|---|---|---|
| `/customers` | Có | Có `{page, page_size, total}` | Lặp cho tới khi số row thô bằng `total` |
| `/bookings` | Có | Có `{page, page_size, total}` | Lặp cho tới khi số row thô bằng `total` |
| `/hotels` | Có | Có `{page, page_size, total}` | Lặp cho tới khi số row thô bằng `total` |
| `/transactions` | **Không** theo Swagger hiện tại | **Không** | Một response dữ liệu đầy đủ |

`/transactions` **không khai** `page`/`page_size` trong contract hiện tại, nên Team B không
gửi hai tham số đó tới endpoint này. Đây là mô tả contract, không phải mô tả hành vi server:
việc một môi trường có bỏ qua query lạ hay không là chi tiết triển khai không được ghi trong
Swagger, và Team B **không** dựa vào nó. Nếu sau này `/transactions` khai pagination, client
chuyển sang lặp theo `pagination.total` mà không cần sửa code — dạng response quyết định, xem
mục phân trang bên dưới.

Response dùng chung envelope:

```json
{"success": true, "message": "OK", "data": []}
```

`success` mặc định `true`, `message` mặc định `"OK"`. `data` luôn nullable: list endpoint trả `list[XRead]` hoặc `null`, endpoint đơn lẻ trả `XRead` hoặc `null`. Lỗi validation `422` dùng schema `HTTPValidationError` (`detail[]` gồm `loc`, `msg`, `type`, `input`, `ctx`), và chỉ khai báo trên các operation có request body hoặc tham số path.

## Ma trận tương thích bốn model nguồn

Bảng này trả lời **ba câu hỏi khác nhau** cho từng field. Chúng hay bị gộp làm một, và
gộp nhầm thì model sẽ chấp nhận đúng thứ lẽ ra phải bị từ chối:

- **Key bắt buộc**: field phải xuất hiện trong JSON.
- **Giá trị có thể null**: key có xuất hiện, nhưng giá trị là `null`.
- **Có thể vắng khỏi JSON**: key không xuất hiện. Đây **không** giống `null`.

Cột "Kiểu Team B hiện tại" và ba cột trả lời được đối chiếu với `openapi.yaml` và với
model trong `contracts/` **tại thời điểm cập nhật bảng** (2026-08-21). Bảng là Markdown
tĩnh: **không** có test nào sinh lại nó, và contract test chỉ khóa riêng hành vi của năm
field Hotel chứ không đối chiếu đủ 42 dòng. Nói cách khác bảng không tự đúng theo thời
gian.

Vì vậy: khi OpenAPI của Team A đổi, hoặc khi một model trong `contracts/` đổi, hãy cập
nhật bảng này **và** contract test tương ứng **trong cùng một commit** với thay đổi đó.
Bảng lệch mà không ai biết còn tệ hơn không có bảng, vì nó được đọc như nguồn tra cứu.

| Endpoint / model | Field | Kiểu Team B hiện tại | Key bắt buộc? | Giá trị có thể null? | Có thể vắng khỏi JSON? | Nguồn xác nhận | Hành động Team B |
|---|---|---|:---:|:---:|:---:|---|---|
| `/customers` · `CustomerRead` | `id` | `int` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/customers` · `CustomerRead` | `full_name` | `str` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/customers` · `CustomerRead` | `email` | `str` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/customers` · `CustomerRead` | `phone` | `str` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/customers` · `CustomerRead` | `date_of_birth` | `date | None` | Có | Có | Không | OpenAPI trong repo | Giữ nguyên: đã là required-but-nullable |
| `/customers` · `CustomerRead` | `gender` | `str | None` | Có | Có | Không | OpenAPI trong repo | Giữ nguyên: đã là required-but-nullable |
| `/customers` · `CustomerRead` | `nationality` | `str | None` | Có | Có | Không | OpenAPI trong repo | Giữ nguyên: đã là required-but-nullable |
| `/customers` · `CustomerRead` | `created_at` | `datetime` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/customers` · `CustomerRead` | `updated_at` | `datetime` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/hotels` · `HotelRead` | `id` | `int` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/hotels` · `HotelRead` | `name` | `str` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/hotels` · `HotelRead` | `address` | `str | None` | Có | Có | Không | OpenAPI + Team A xác nhận (2026-08-19) | Giữ nguyên: đã là required-but-nullable |
| `/hotels` · `HotelRead` | `city` | `str | None` | Có | Có | Không | OpenAPI + Team A xác nhận (2026-08-19) | Giữ nguyên: đã là required-but-nullable |
| `/hotels` · `HotelRead` | `country` | `str | None` | Có | Có | Không | OpenAPI + Team A xác nhận (2026-08-19) | Giữ nguyên: đã là required-but-nullable |
| `/hotels` · `HotelRead` | `star_rating` | `int | None` | Có | Có | Không | OpenAPI + Team A xác nhận (2026-08-19) | Giữ nguyên: đã là required-but-nullable |
| `/hotels` · `HotelRead` | `description` | `str | None` | Có | Có | Không | OpenAPI + Team A xác nhận (2026-08-19) | Giữ nguyên: đã là required-but-nullable |
| `/hotels` · `HotelRead` | `created_at` | `datetime` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/hotels` · `HotelRead` | `updated_at` | `datetime` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/bookings` · `BookingRead` | `id` | `int` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/bookings` · `BookingRead` | `customer_id` | `int` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/bookings` · `BookingRead` | `hotel_id` | `int` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/bookings` · `BookingRead` | `promotion_id` | `int | None` | Có | Có | Không | OpenAPI trong repo | Giữ nguyên: đã là required-but-nullable |
| `/bookings` · `BookingRead` | `booking_date` | `date` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/bookings` · `BookingRead` | `check_in` | `date` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/bookings` · `BookingRead` | `check_out` | `date` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/bookings` · `BookingRead` | `status` | `BookingStatus` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/bookings` · `BookingRead` | `currency` | `str` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/bookings` · `BookingRead` | `total_amount` | `Decimal` | **Không** | Không | **Có** | OpenAPI: **không** nằm trong `required`; Team A **chưa xác nhận** | **Chưa đổi.** Model Team B đang chặt hơn contract: thiếu key thì dòng bị quarantine. Chờ Team A xác nhận trước khi nới |
| `/bookings` · `BookingRead` | `hotel_name` | không map | **Không** | Có | **Có** | OpenAPI: optional và nullable | Không map vào model; `extra="ignore"` bỏ qua. Tên khách sạn lấy từ `/hotels` |
| `/bookings` · `BookingRead` | `hotel_city` | không map | **Không** | Có | **Có** | OpenAPI: optional và nullable | Không map vào model; `extra="ignore"` bỏ qua |
| `/bookings` · `BookingRead` | `hotel_country` | không map | **Không** | Có | **Có** | OpenAPI: optional và nullable | Không map vào model; `extra="ignore"` bỏ qua |
| `/bookings` · `BookingRead` | `created_at` | `datetime` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/bookings` · `BookingRead` | `updated_at` | `datetime` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/transactions` · `TransactionRead` | `id` | `int` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/transactions` · `TransactionRead` | `booking_id` | `int` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/transactions` · `TransactionRead` | `payment_method` | `str` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/transactions` · `TransactionRead` | `amount` | `Decimal` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/transactions` · `TransactionRead` | `currency` | `str` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/transactions` · `TransactionRead` | `status` | `TransactionStatus` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/transactions` · `TransactionRead` | `provider_ref` | `str | None` | Có | Có | Không | OpenAPI trong repo | Giữ nguyên: đã là required-but-nullable |
| `/transactions` · `TransactionRead` | `created_at` | `datetime` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |
| `/transactions` · `TransactionRead` | `updated_at` | `datetime` | Có | Không | Không | OpenAPI trong repo | Giữ nguyên |

### Đọc bảng này thế nào

Team A mới chỉ xác nhận **giá trị có thể null** cho năm field Hotel (`address`, `city`,
`country`, `star_rating`, `description`). Họ **không** xác nhận rằng các key đó có thể
vắng. Vì vậy model Team B khai chúng là bắt buộc-nhưng-nullable: `null` thì parse được,
còn thiếu hẳn key thì dòng đó bị quarantine như mọi vi phạm contract khác.

Hai tình huống dưới đây hay bị gộp làm một, nhưng hệ thống xử lý khác hẳn nhau:

- **`city = null` là hợp lệ.** Contract cho phép, model parse được, và lần chạy tiếp tục
  bình thường. Hệ quả là `favorite_location` của khách có khách sạn đó không xác định
  được, và điều đó **được ghi lại**: Feature Dataset giữ nguyên `favorite_hotel_id`, đặt
  `favorite_location = null`, và sinh một Data Quality Issue `favorite_hotel_city_missing`
  trong `data_quality_report.json`. Chuỗi rỗng và chuỗi chỉ có khoảng trắng được xử lý y
  hệt `null` — cả ba đều là "có khách sạn nhưng không có địa điểm dùng được".
- **Key `city` vắng hoặc sai kiểu là vi phạm contract.** Dòng đó không parse được, được
  ghi vào `parse_errors["/hotels"]`, và **Sprint 1 dừng ngay tại đó** — trước khi tính
  metric, trước Feature Dataset, trước khi publish bất kỳ artifact nào.

Chỉ `/hotels` có cơ chế dừng này. `/customers`, `/bookings` và `/transactions` vẫn cách
ly từng dòng lỗi rồi chạy tiếp, vì ở đó một dòng hỏng chỉ mất đúng dòng đó. `/hotels`
là bảng tham chiếu gốc của `favorite_location`, nên một khách sạn không parse được sẽ
âm thầm xóa địa điểm của **mọi** khách hàng chọn nó làm khách sạn yêu thích, trong khi
báo cáo vẫn ghi `COMPLETE`. Snapshot thô của cả bốn endpoint đã được ghi xuống đĩa
trước khi dừng, nên vẫn còn nguyên bằng chứng Team A trả về những gì.

Với Customer, Booking và Transaction, Team B **không tự nới** model dựa trên dữ liệu mẫu.
Một field chưa từng thấy `null` trong seed hiện tại không có nghĩa là nó không thể `null`;
chỉ có contract hoặc xác nhận của Team A mới kết luận được. Riêng
`BookingRead.total_amount` đang có mâu thuẫn thật: OpenAPI **không** liệt kê nó trong
`required`, trong khi model Team B khai bắt buộc. Nếu Team A bỏ field này đi thì dòng
booking sẽ bị quarantine chứ không âm thầm sai — nhưng đây vẫn là câu hỏi mở, xem mục
cuối tài liệu.

### Mỗi lần chạy đọc toàn bộ nguồn

Ba khái niệm dưới đây hay bị gộp làm một, nên tách rõ trước:

- **`updated_at`** là metadata của **một bản ghi**: lần cuối bản ghi đó đổi.
- **Full snapshot** là **phạm vi đọc của cả lần chạy**: đọc hết mọi bản ghi hiện có.
- **Watermark** là mốc để chỉ lấy **phần đã thay đổi** kể từ lần chạy trước.

Sprint 1 dùng khái niệm thứ nhất, luôn làm khái niệm thứ hai, và **không bao giờ** làm
khái niệm thứ ba. Mỗi lần chạy đọc đầy đủ cả bốn nguồn `/customers`, `/hotels`,
`/bookings`, `/transactions`.

`updated_at` **vẫn được dùng** — nó nằm nguyên trong raw snapshot, và identity
resolution vẫn dựa vào nó để chọn bản ghi canonical khi có trùng. Thứ bị cấm là dùng nó
để **giới hạn phạm vi đọc**.

Lý do: semantics của `updated_at` cho mục đích incremental sync **chưa được Team A
chốt**. Chừng nào chưa có cam kết rằng mọi thay đổi đều làm `updated_at` nhích lên, một
lần chạy lọc theo mốc đó có thể bỏ sót bản ghi vừa đổi trạng thái — doanh thu tính ra
sai mà không có dấu hiệu nào để nhận ra. Nó cũng làm lần chạy mất tính tái lập: kết quả
sẽ phụ thuộc vào việc lần chạy trước diễn ra khi nào.

Đây là **chính sách nội bộ của Team B**, không chờ Team A trả lời. Nếu sau này Team A
công bố cam kết về `updated_at`, việc đổi chính sách cần một quyết định riêng có ghi
chép, không phải một lần refactor.

Vì vậy Team B không có, và không được thêm: biến cấu hình watermark, tham số CLI, field
manifest hay file state lưu mốc thời gian. Trong manifest, `fetched_at` là **bằng chứng
lần chạy này đọc mỗi nguồn lúc nào**, không phải mốc để lần sau đọc tiếp từ đó.

Client từ chối ngay ở tầng dựng request nếu có ai truyền `updated_at`, `updated_since`,
`since` hay tên tương đương làm query — lỗi xảy ra **trước** khi request rời máy.

**Quan hệ với pagination.** Pagination **không** biến ingestion thành incremental. Nó chỉ
chia một lần đọc đầy đủ thành nhiều trang. Đọc trang đầu rồi dừng cũng sai y như lọc theo
watermark, chỉ khác cách sai.

Client hiện hỗ trợ **cả hai dạng response**, và chính response quyết định dùng dạng nào:

| Response Team A | Client làm gì |
|---|---|
| Không có khối `pagination` ở top level | Đúng một GET **không query**, `data` là toàn bộ nguồn. Hiện là dạng của `/transactions` |
| Có khối `pagination` ở top level | Đọc trang đầu **vẫn không query**, rồi lặp tới khi số row thô nhận được bằng `pagination.total`. Hiện là dạng của `/customers`, `/bookings`, `/hotels` |

Khối `pagination` là **sibling của `data`**, không lồng bên trong:

```json
{"success": true, "message": "OK", "data": [], "pagination": {"page": 1, "page_size": 20, "total": 42}}
```

Vài điểm dễ làm sai, nên nói rõ:

- **Request đầu tiên không mang `page` hay `page_size`.** Đây là quy tắc của Team B, không
  phải suy ra từ hành vi của một môi trường: request đầu luôn hỏi nguồn "toàn bộ những gì
  có", và chính response cho biết nguồn đó có phân trang hay không. Nhờ vậy client không
  phải biết trước endpoint nào phân trang, và không phụ thuộc vào việc server xử lý ra sao
  với query mà contract không khai. Từ trang thứ hai, client dùng đúng `page_size` mà
  **server công bố**, không phải một con số Team B tự chọn.
- **Đếm trên row thô, không phải row parse thành công.** Một record hỏng vẫn là một record
  Team A đã gửi và vẫn tính vào `total`; nó được quarantine như thường lệ.
- **Từng trang phải lấp đúng ô của nó.** Trang thứ `n` phải mang đúng
  `min(page_size, total - offset)` row. Chỉ đối chiếu tổng cuối cùng với `total` là chưa
  đủ: với `total=25`, `page_size=10`, ba trang 5 + 10 + 10 vẫn cộng ra 25 và không id nào
  lặp, nhưng năm row lẽ ra thuộc trang đầu đã biến mất và năm row ngoài phạm vi vào thay.
  Trang cuối được phép ngắn, đúng bằng phần dư; mọi trang khác thì không.
- **Không có câu trả lời đúng một nửa.** Ngoài quy tắc trên, lần đọc còn **thất bại** khi
  metadata thiếu field hoặc sai kiểu, trang không tiến lên, `total`/`page_size` đổi giữa
  chừng, một trang mất khối `pagination`, hoặc cùng một record id xuất hiện ở hai trang.
  Thất bại luôn xảy ra **trước** khi publish, chứ không publish một snapshot thiếu. Record
  id trùng giữa hai trang là lỗi contract phân trang của Team A, **không phải** quy tắc
  nghiệp vụ về bản ghi trùng — quy tắc đó thuộc identity resolution và không đổi.
- **Giới hạn của phía client: không phát hiện được mọi thay đổi giữa các request.**
  Những kiểm tra trên bắt các lỗi **cấu trúc** — metadata sai, trang thiếu hoặc dư row,
  `total` đổi giữa chừng, id trùng. Chúng **không** bắt được trường hợp dữ liệu nguồn
  thay đổi giữa hai request mà mọi trang vẫn đủ kích thước, `total` giữ nguyên và không
  id nào lặp. Ví dụ: giữa lúc đọc trang 1 và trang 2, một record bị xóa và một record
  khác được thêm vào. Số lượng khớp, ô nào cũng đầy, không có id trùng — nhưng kết quả
  là một tập hợp **không tồn tại ở bất kỳ thời điểm nào**, ghép từ hai trạng thái khác
  nhau của nguồn.

  Không có cách nào để phía client tự đóng khoảng trống này: tính nhất quán
  point-in-time giữa các trang phải do **server bảo đảm** — bằng snapshot isolation,
  cursor ổn định, hay một cơ chế tương đương. Vì vậy đừng đọc phần trên thành "client
  luôn chặn được snapshot thiếu"; đúng hơn là **client chặn được mọi lỗi mà nó có thể
  thấy từ response**.

  Hệ quả cho việc nghiệm thu: một lần chạy live chỉ được gọi là **snapshot hoàn chỉnh**
  sau khi Team A xác nhận cơ chế snapshot consistency, cursor, hoặc bảo đảm tương đương.
  Chừng nào chưa có xác nhận đó, evidence live nên được mô tả là "đọc đủ số row Team A
  công bố tại thời điểm chạy", không phải "ảnh chụp nhất quán của nguồn". Đây là câu
  hỏi cần đưa vào danh sách chờ Team A trả lời ở cuối tài liệu.
- **Team B chưa dùng `sort` và `order`.** Client không gửi hai tham số này, nên danh sách
  giá trị hợp lệ của chúng không chặn hạng mục này. Chúng cũng không bị chính sách full
  snapshot chặn nếu sau này cần tới.

**Đã kiểm chứng trên môi trường Team A thật.** Một lần đọc nguồn live đã đi qua cả hai dạng
response trong cùng một lần chạy: ba endpoint phân trang được lặp tới khi đủ `total`, còn
`/transactions` đọc một response đầy đủ. Bằng chứng của lần chạy đó nằm ở
[receipt 20260824T041940Z-9f58f1ce](../evidence/20260824T041940Z-9f58f1ce/team_a_source_read.json)
— xem mục [Bằng chứng đọc nguồn](#bằng-chứng-đọc-nguồn) về phạm vi receipt chứng minh được.
Các nhánh **lỗi** của phân trang (metadata sai kiểu, trang thiếu row, `total` đổi giữa chừng,
id trùng giữa hai trang) vẫn được kiểm bằng mock offline: chúng không thể dựng lên trên nguồn
thật theo yêu cầu.

### Đếm row ở tầng ingestion: received / parsed / failed

Mỗi lần chạy ghi vào `manifest.json` một khối `ingestion_counts`, tách theo từng
endpoint nguồn:

```json
{"ingestion_counts": {"/customers": {"received": 42, "parsed": 42, "failed": 0}}}
```

| Count | Nghĩa |
|---|---|
| `received` | Số row thô Team A gửi, **cộng trên mọi trang** đã đọc |
| `parsed` | Số row model nguồn nhận được |
| `failed` | Số row không parse được; đúng bằng số phần tử trong `parse_errors` của endpoint đó |

Bất biến: **`received == parsed + failed`**. Ba số được thu thập **độc lập** — `received`
cộng từ raw page, `parsed` đếm từng lần model nhận, `failed` lấy từ danh sách quarantine —
chính vì vậy chúng **có thể** lệch nhau. Nếu lệch, lần chạy dừng và không publish count
nào. Nếu suy `parsed = received - failed` thì bất biến luôn đúng theo định nghĩa và không
chứng minh được gì.

Bốn điểm dễ hiểu nhầm:

- **Đây là con số của riêng tầng ingestion.** Không phải số dòng Feature Dataset, không
  phải số sau identity resolution, không phải số quarantine nghiệp vụ trong Data Quality
  Report. Các con số kia trả lời câu hỏi khác và sinh ra ở tầng sau.
- **`failed` là lỗi parse model nguồn**, tức row đã nhận nhưng không khớp contract. Nó
  khác với quarantine nghiệp vụ: một booking mồ côi parse hoàn toàn bình thường và **không**
  tính vào `failed`, dù nó bị loại ở tầng chất lượng dữ liệu.
- **Count chỉ hoàn chỉnh sau khi generator của endpoint được đọc hết.** Client đọc lười,
  nên hỏi count khi mới đọc dở sẽ bị **từ chối** thay vì trả về một con số trông như đầy
  đủ. `run_sprint1` lấy count sau khi cả bốn nguồn đã materialize.
- **Lỗi phân trang không phải một row `failed`.** Nó là lỗi hạ tầng và làm hỏng cả lần
  đọc; không có count nào được publish. `failed` chỉ dành cho row đã nhận được nhưng không
  parse được.

Khối này **chỉ chứa số**. Không có row thô, email, số điện thoại, tên hay chi tiết lỗi
parse nào được ghi vào manifest.

Trường `counts` cũ trong manifest giữ nguyên ý nghĩa và nguyên consumer của nó; khối mới
là bổ sung, không thay thế.

### Telemetry của từng request tới Team A

Manifest của mỗi lần chạy còn ghi `source_request_telemetry`: mỗi **request HTTP** một
bản ghi, gom theo endpoint logic. Một endpoint có phân trang thì có nhiều bản ghi, mỗi
trang một bản.

```json
{"source_request_telemetry": {"/transactions": [{
  "request_number": 1, "request_kind": "initial",
  "started_at_utc": "2026-08-22T03:43:47.486911+00:00",
  "completed_at_utc": "2026-08-22T03:43:47.499245+00:00",
  "duration_ms": 12, "http_status": 200,
  "team_a_request_id": "...", "pagination": null, "received_rows": 42
}]}}
```

| Field | Nghĩa |
|---|---|
| `request_number` | Thứ tự request trong endpoint đó, bắt đầu từ 1 |
| `request_kind` | `initial` cho request đầu (không query) hoặc `pagination` cho các trang sau |
| `started_at_utc`, `completed_at_utc` | Thời điểm UTC, ISO-8601 |
| `duration_ms` | Thời lượng request, làm tròn tới mili giây |
| `http_status` | Mã HTTP, hoặc `null` khi không nhận được response nào |
| `team_a_request_id` | Giá trị header `X-Request-ID` Team A trả về, hoặc `null` khi thiếu |
| `pagination` | Ba số `page`, `page_size`, `total` server công bố, hoặc `null` |
| `received_rows` | Số row trong `data` của **riêng response thành công** |

**Danh sách cấm lưu.** Đây là allowlist, không phải bộ lọc: chỉ những field trên được
ghi, và schema từ chối field lạ ngay khi dựng. Tuyệt đối không có API key, header
`Authorization`, cookie hay bất kỳ header nào khác; không có query string; không có
payload thô, nội dung response hay văn bản exception; không có email, số điện thoại, tên
hiển thị hay bất kỳ trường nào của customer/hotel.

**Request lỗi vẫn để lại dấu.** Một lần gọi trả `503` sau 900ms là thông tin đáng giữ để
đối chiếu; nội dung nó trả về thì không. Với lỗi transport, `http_status` là `null`. Việc
ghi telemetry **không** đổi hành vi hiện có: lần chạy lỗi vẫn không publish dataset,
report hay manifest — telemetry của lần chạy đó chỉ nằm trong client để soi lúc debug.

**`team_a_request_id` chỉ là correlation ID.** Nó dùng để ghép hai phía của cùng một
cuộc gọi khi cần điều tra. Nó **không** chứng minh danh tính của bên gọi, không phải
định danh của Team A, Team B hay Team C, và không nên được dùng làm căn cứ xác thực.

**Khối này không phải là receipt.** Telemetry trong manifest là *operational provenance*:
nó đi kèm mọi lần chạy, phục vụ vận hành và debug, và sống cùng vòng đời của thư mục
artifact. Bằng chứng bền vững là một thứ khác — file
`docs/sprint1/evidence/<source_run_id>/team_a_source_read.json`, chỉ sinh ra khi chạy
opt-in và khi toàn bộ kiểm tra tự động đạt. Quy ước lưu trữ, owner, retention và danh
sách kiểm tra nằm trong [README của thư mục evidence](../evidence/README.md).

Nói ngắn: telemetry cho biết lần chạy đã gọi những gì; receipt là thứ được trích dẫn ra
ngoài. Đừng dùng khối telemetry thay cho receipt.

Endpoint được dùng làm khóa là **đường dẫn logic** (`/customers`), không phải URL có
prefix, nên provenance không đứt khi chuyển sang `/api/v1`.

### Ngày chốt ảnh chụp của một lần chạy live

`as_of_date` là **ngày chốt ảnh chụp dữ liệu** — mốc mà mọi metric được tính tới — chứ
không phải ngày chạy lệnh. Hai thứ này thường trùng nhau nên hay bị gọi lẫn, nhưng khi
khác nhau thì hậu quả rất khác nhau.

Sprint 1 **từ chối bắt đầu** một lần chạy `live` nếu `as_of_date` lớn hơn ngày hiện tại
theo múi giờ `Asia/Ho_Chi_Minh`. Lý do: hỏi nguồn live một ngày chốt chưa xảy ra sẽ cho
ra ảnh chụp trông đầy đủ nhưng thiếu mọi booking và thanh toán còn chưa phát sinh — sai
mà không có dấu hiệu nào để nhận ra về sau. Ngày **bằng hôm nay** là hợp lệ.

| Mode | Nguồn dữ liệu | `as_of_date` ở tương lai |
|---|---|---|
| `live` | API Team A thật | **Bị chặn** |
| `fixture` | Dữ liệu tất định trong repo | Cho phép |
| `backtest` | Dựng lại lịch sử | Cho phép |

Mode được **khai báo tường minh** bởi bên gọi, không suy ra từ URL, hostname, transport
hay thư mục output: một mock server và Team A thật nhìn từ trong pipeline là giống nhau,
và đoán sai theo chiều nào cũng tệ hơn là được cho biết. Mặc định là `live` vì đó là mode
chặt nhất, nên bên gọi quên khai báo thì bị kiểm tra chặt hơn chứ không lỏng hơn. Tên mode
sai thì báo lỗi ngay, không âm thầm quay về một mode khác.

Kiểm tra này chạy **trước mọi thao tác**: trước request đầu tiên tới Team A, trước khi có
`run_id`, và trước khi tạo bất kỳ thư mục hay file nào dưới `raw`, `output`, `reports`.

**Đừng nhầm với mốc cắt transaction.** Mốc cắt quyết định giao dịch nào được tính vào
doanh thu bên trong một lần chạy; kiểm tra ở đây chỉ quyết định lần chạy có được bắt đầu
hay không. Hai thứ độc lập, và hạng mục này không đổi cách tính bất kỳ metric nào.

## Customer

### Response `CustomerRead`

| Field | Kiểu | Bắt buộc | Nullable | Ý nghĩa |
|---|---|---:|---:|---|
| `id` | integer | Có | Không | Customer ID nguồn |
| `full_name` | string | Có | Không | Tên khách hàng |
| `email` | string | Có | Không | Email nguồn |
| `phone` | string | Có | Không | Số điện thoại nguồn |
| `date_of_birth` | date | Có | Có | Ngày sinh |
| `gender` | string | Có | Có | Giới tính |
| `nationality` | string | Có | Có | Quốc tịch |
| `created_at` | datetime | Có | Không | Thời điểm tạo |
| `updated_at` | datetime | Có | Không | Thời điểm cập nhật |

Swagger không áp dụng format `email` cho `CustomerRead`; Team B kiểm tra chất lượng email ở task Data Quality.

`gender` là string tự do, contract không khai báo enum. Giá trị hợp lệ do dữ liệu quyết định, cần chuẩn hóa ở `S1-DATA-02`.

### Request `CustomerCreate`

| Field | Kiểu | Bắt buộc | Nullable | Ràng buộc |
|---|---|---:|---:|---|
| `full_name` | string | Có | Không | — |
| `email` | string | Có | Không | format `email` |
| `phone` | string | Có | Không | — |
| `date_of_birth` | date | Không | Có | — |
| `gender` | string | Không | Có | — |
| `nationality` | string | Không | Có | — |

Khác biệt với response: `date_of_birth`, `gender`, `nationality` không bắt buộc khi tạo nhưng luôn có mặt khi đọc; `email` chỉ được validate format ở chiều ghi.

## Hotel

### Response `HotelRead`

| Field | Kiểu | Bắt buộc | Nullable | Ý nghĩa |
|---|---|---:|---:|---|
| `id` | integer | Có | Không | Hotel ID |
| `name` | string | Có | Không | Tên khách sạn |
| `address` | string | Có | Có | Địa chỉ |
| `city` | string | Có | Có | Thành phố |
| `country` | string | Có | Có | Quốc gia |
| `star_rating` | integer | Có | Có | Hạng sao |
| `description` | string | Có | Có | Mô tả |
| `created_at` | datetime | Có | Không | Thời điểm tạo |
| `updated_at` | datetime | Có | Không | Thời điểm cập nhật |

### Request `HotelCreate`

| Field | Kiểu | Bắt buộc | Nullable | Ràng buộc |
|---|---|---:|---:|---|
| `name` | string | Có | Không | — |
| `address` | string | Không | Có | — |
| `city` | string | Không | Có | — |
| `country` | string | Không | Có | — |
| `star_rating` | integer | Không | Có | `minimum` 1, `maximum` 5 |
| `description` | string | Không | Có | — |

Ràng buộc `1..5` của `star_rating` chỉ tồn tại ở chiều ghi. `HotelRead` không lặp lại ràng buộc này, nên Team B không được giả định dữ liệu đọc về luôn nằm trong `1..5`.

## Booking

### Response `BookingRead`

| Field | Kiểu | Bắt buộc | Nullable | Ý nghĩa |
|---|---|---:|---:|---|
| `id` | integer | Có | Không | Booking ID |
| `customer_id` | integer | Có | Không | Tham chiếu `Customer.id` |
| `hotel_id` | integer | Có | Không | Tham chiếu `Hotel.id` |
| `promotion_id` | integer | Có | Có | Promotion ID |
| `booking_date` | date | Có | Không | Ngày tạo booking nghiệp vụ |
| `check_in` | date | Có | Không | Ngày nhận phòng |
| `check_out` | date | Có | Không | Ngày trả phòng |
| `status` | enum | Có | Không | Trạng thái booking |
| `currency` | string | Có | Không | Đơn vị tiền tệ |
| `total_amount` | decimal string | Không | Không | Giá trị booking do API trả về, mặc định `"0"` |
| `hotel_name` | string | Không | Có | Tên hotel đi kèm nếu có |
| `hotel_city` | string | Không | Có | Thành phố hotel đi kèm nếu có |
| `hotel_country` | string | Không | Có | Quốc gia hotel đi kèm nếu có |
| `created_at` | datetime | Có | Không | Thời điểm tạo bản ghi |
| `updated_at` | datetime | Có | Không | Thời điểm cập nhật |

`status`: `pending`, `confirmed`, `cancelled`, `completed`.

`total_amount` là chuỗi số theo pattern `^(?!^[-+.]*$)[+-]?0*\d*\.?\d*$`. Pattern chấp nhận dấu `+`/`-` dẫn đầu, nên contract không loại trừ giá trị âm; Team B phải tự kiểm tra dấu ở task Data Quality. Ba field `hotel_name`, `hotel_city`, `hotel_country` là dữ liệu denormalize không bắt buộc, không thay thế được `GET /hotels`.

### Request `BookingCreate`

| Field | Kiểu | Bắt buộc | Nullable | Ràng buộc |
|---|---|---:|---:|---|
| `customer_id` | integer | Có | Không | — |
| `hotel_id` | integer | Có | Không | — |
| `promotion_id` | integer | Không | Có | — |
| `booking_date` | date | Có | Không | — |
| `check_in` | date | Có | Không | — |
| `check_out` | date | Có | Không | — |
| `currency` | string | Không | Không | mặc định `USD` |
| `status` | enum | Không | Không | mặc định `pending` |

Thiếu `booking_date` trả về `422`. `BookingCreate` không nhận `total_amount` và các field `hotel_*`; đây là giá trị do Team A tính hoặc bổ sung phía server.

### Request `BookingStatusUpdate`

| Field | Kiểu | Bắt buộc | Nullable | Ràng buộc |
|---|---|---:|---:|---|
| `status` | enum | Có | Không | `pending`, `confirmed`, `cancelled`, `completed` |

Đây là operation ghi duy nhất ngoài các `POST`. Team B không gọi, nhưng cần biết `status` có thể đổi sau khi trích xuất, nên snapshot dữ liệu phải ghi kèm thời điểm lấy.

## Transaction

### Response `TransactionRead`

| Field | Kiểu | Bắt buộc | Nullable | Ý nghĩa |
|---|---|---:|---:|---|
| `id` | integer | Có | Không | Transaction ID |
| `booking_id` | integer | Có | Không | Tham chiếu `Booking.id` |
| `payment_method` | string | Có | Không | Phương thức thanh toán |
| `amount` | decimal string | Có | Không | Số tiền giao dịch |
| `currency` | string | Có | Không | Đơn vị tiền tệ |
| `status` | enum | Có | Không | Trạng thái giao dịch |
| `provider_ref` | string | Có | Có | Mã tham chiếu nhà cung cấp |
| `created_at` | datetime | Có | Không | Thời điểm tạo |
| `updated_at` | datetime | Có | Không | Thời điểm cập nhật |

`status`: `pending`, `paid`, `failed`, `refunded`.

`amount` dùng cùng pattern decimal string với `Booking.total_amount` và cũng không chặn giá trị âm.

### Request `TransactionCreate`

| Field | Kiểu | Bắt buộc | Nullable | Ràng buộc |
|---|---|---:|---:|---|
| `booking_id` | integer | Có | Không | — |
| `payment_method` | string | Có | Không | `minLength` 1, `maxLength` 50 |
| `amount` | number hoặc decimal string | Có | Không | nhánh `number` có `minimum` 0; nhánh string chỉ theo pattern |
| `currency` | string | Không | Không | mặc định `USD` |
| `status` | enum | Không | Không | mặc định `pending` |
| `provider_ref` | string | Không | Có | — |

Ràng buộc `minimum: 0` chỉ áp dụng cho nhánh `number`. Nếu client gửi `amount` dạng chuỗi thì giá trị âm vẫn qua được validation.

## Payment Method

### Response `PaymentMethodRead`

| Field | Kiểu | Bắt buộc | Nullable | Ý nghĩa |
|---|---|---:|---:|---|
| `id` | integer | Có | Không | Payment Method ID |
| `name` | string | Có | Không | Tên phương thức thanh toán |
| `created_at` | datetime | Có | Không | Thời điểm tạo |
| `updated_at` | datetime | Có | Không | Thời điểm cập nhật |

### Request `PaymentMethodCreate`

| Field | Kiểu | Bắt buộc | Nullable | Ràng buộc |
|---|---|---:|---:|---|
| `name` | string | Có | Không | — |

`Transaction.payment_method` là string tự do, không phải khóa ngoại trỏ tới `PaymentMethod.id` hay `PaymentMethod.name`. Contract không ràng buộc hai bên với nhau, xem mục "Cần Team A xác nhận".

## Khóa identity

Mục này chỉ ghi nhận các khóa mà contract phơi ra. Thứ tự ưu tiên đối sánh, hợp nhất và cách ly bản ghi trùng thuộc `S1-C360-03`.

| Thực thể | Khóa chính | Khóa ngoại | Khóa tự nhiên ứng viên |
|---|---|---|---|
| Customer | `id` (integer) | — | `email`, `phone` |
| Hotel | `id` (integer) | — | `name` + `city` |
| Booking | `id` (integer) | `customer_id`, `hotel_id`, `promotion_id` | — |
| Transaction | `id` (integer) | `booking_id` | `provider_ref` khi khác `null` |
| Payment Method | `id` (integer) | — | `name` |

Ghi nhận về identity của Customer:

- `Customer.id` là field bắt buộc, không `null`, và được Team B dùng làm canonical customer ID cho Customer Profile ở `S1-C360-02`; mọi bản ghi Team B sinh ra phải giữ lại được giá trị này. Tuy nhiên, contract không khai báo `id` là unique.
- `email` và `phone` bắt buộc và không `null` trong `CustomerRead`, nên dùng được làm khóa tự nhiên ứng viên. Contract không khai báo ràng buộc unique cho `id`, `email` hoặc `phone`; tính duy nhất cần được Team B kiểm tra từ dữ liệu thực tế hoặc Team A xác nhận.
- `email` ở chiều đọc không có format `email`, `phone` không có pattern. Hai field này phải qua chuẩn hóa trước khi dùng để đối sánh identity.
- Contract không có field version hay etag. `updated_at` là tín hiệu duy nhất để phát hiện thay đổi giữa hai lần trích xuất.
- Không có field nào đánh dấu bản ghi bị xóa hoặc bị hợp nhất phía Team A.

## Quan hệ

```text
Customer.id      <- Booking.customer_id      (bắt buộc, không null)
Hotel.id         <- Booking.hotel_id         (bắt buộc, không null)
Booking.id       <- Transaction.booking_id   (bắt buộc, không null)
Booking.promotion_id -> không có resource tương ứng trong contract
Transaction.payment_method ~ PaymentMethod.name (không phải khóa ngoại, chỉ là string tự do)
```

Đường đi Customer-to-Booking-to-Hotel: nối `Customer.id` với `Booking.customer_id`, rồi nối `Booking.hotel_id` với `Hotel.id`. Doanh thu và số lần booking của một customer đi qua `Booking`; muốn xuống tới mức thanh toán thì nối tiếp `Transaction.booking_id`.

Contract không bảo đảm tham chiếu luôn hợp lệ. Kiểm tra và cách ly bản ghi lỗi thuộc các task Data Quality.

## Ngoài phạm vi Task 01

- Customer 360 Model: `S1-C360-02`.
- Identity Business Rule: `S1-C360-03`.
- Công thức metrics và revenue: `S1-ANL-01`.
- Cleaning, quarantine và Data Quality Report: `S1-DATA-02` đến `S1-DATA-05`.

## Cần Team A xác nhận

- Base URL và version path của môi trường tích hợp.
- Timezone áp dụng cho các field datetime.
- Kế hoạch filter khi dữ liệu production tăng. Phân trang đã có trên `/customers`, `/bookings` và `/hotels`; `/transactions` có nằm trong kế hoạch phân trang không, và khi nào?
- `Booking.promotion_id` trỏ tới thực thể nào? Contract không có endpoint hay schema Promotion, nên Team B hiện không giải mã được giá trị này và không dùng được cho phân tích khuyến mãi.
- `Transaction.payment_method` là string tự do trong khi tồn tại resource `/payment-methods`. Giá trị của field này có bắt buộc khớp `PaymentMethod.name` không, và có bảng giá trị hợp lệ cố định không?
- Pattern decimal string của `Booking.total_amount` và `Transaction.amount` cho phép dấu âm. Giá trị âm có phải trạng thái hợp lệ (ví dụ điều chỉnh, hoàn tiền) hay là dữ liệu lỗi?
- Contract không khai báo unique cho `Customer.id`, `email`, `phone`. Team A có bảo đảm ba field này duy nhất ở tầng database không?
- `BookingRead.total_amount` không nằm trong `required` của OpenAPI. Field này có luôn xuất hiện trong response không, và có thể `null` không? Model Team B đang khai bắt buộc và chưa đổi cho tới khi có câu trả lời.
- **(Vẫn mở, quan trọng nhất.)** Pagination đã chạy trên ba endpoint, nhưng Team A có bảo đảm tính nhất quán point-in-time giữa các trang không (snapshot isolation, cursor ổn định, hoặc cơ chế tương đương)? Nếu không, một lần đọc nhiều trang có thể ghép dữ liệu từ hai trạng thái khác nhau của nguồn mà phía client không phát hiện được. Câu hỏi này không được đóng bởi việc đã có receipt: receipt chứng minh **đọc đủ**, không chứng minh **nhất quán**.

## Bằng chứng đọc nguồn

Quy ước:

| Hạng mục | Quyết định |
|---|---|
| Nơi lưu | Git, tại `docs/sprint1/evidence/<source_run_id>/team_a_source_read.json` |
| Owner | Vai trò **Team B pipeline owner** |
| Retention | Vĩnh viễn trong lịch sử Git; receipt đã khử PII và secret |
| Khi nào sinh | Chỉ khi chạy opt-in bằng hai cờ CLI; run thường chỉ giữ telemetry trong manifest |
| Phê duyệt | Không có duyệt tay; receipt chỉ tạo khi kiểm tra tự động đạt |

Chi tiết schema, các kiểm tra tự động và danh sách cấm lưu nằm trong
[README của thư mục evidence](../evidence/README.md).

**Receipt đã có.** Lần đọc nguồn live đầu tiên được ghi nhận tại
[docs/sprint1/evidence/20260824T041940Z-9f58f1ce/team_a_source_read.json](../evidence/20260824T041940Z-9f58f1ce/team_a_source_read.json).
Nó ghi lại một lần chạy: route đã gọi (origin + `/api/v1` + endpoint logic), timing và HTTP
status của từng request, ingestion counts, checksum của raw snapshot, cùng phần tổng hợp
Data Quality — `status = COMPLETE` cho lần chạy đó — và tự khai không chứa PII, raw payload
hay secret. Các con số trong receipt là **dữ liệu của lần chạy đó**, không phải giá trị kỳ
vọng cho những lần sau; tài liệu này cố ý không sao chép count, checksum hay request id ra
ngoài. Đọc số cụ thể thì mở receipt.

**Route được ghi thành ba phần, cả trong manifest lẫn receipt.** `base_url` **chỉ** là
origin (scheme + host, không version, không path, không query); `api_prefix` là route prefix
thực tế của lần chạy đó, lấy từ chính client đã gọi; khóa trong `endpoints` vẫn là logical
path (`/customers`, `/hotels`, `/bookings`, `/transactions`) và không đổi theo prefix. Ba
phần ghép lại cho ra request path đã gửi đi, ví dụ `<origin>` + `/api/v1` + `/customers`.
Manifest ghi prefix rỗng thành `""` — đó là cấu hình root-mounted của fixture và mock local,
không phải thiếu dữ liệu. Manifest và receipt **không** chứa full URL kèm query, API key hay
bất kỳ header nào. Prefix chỉ nhận một trong hai giá trị đã duyệt (`""` và
`/api/v1`), và `TeamAClient` từ chối khởi tạo với giá trị khác — nên một chuỗi tuỳ ý, kể cả
key bị dán nhầm vào `TEAM_A_API_PREFIX`, không được gửi tới Team A và không vào được manifest.
Receipt kiểm lại khi đọc manifest, và cũng bắt `base_url` phải là origin thuần (không path,
query, fragment hay userinfo) để phép ghép ba phần không mơ hồ. Thêm prefix mới cần sửa code,
test và tài liệu; xem [README của thư mục evidence](../evidence/README.md).

**Tên gọi có ràng buộc.** Chừng nào Team A chưa cam kết snapshot consistency giữa các
trang, receipt chỉ được gọi là **source-read evidence**. Nó chứng minh đã đọc xong bốn
nguồn, **không** chứng minh bốn nguồn mô tả cùng một thời điểm. Câu hỏi tương ứng vẫn nằm
trong danh sách chờ Team A ở trên và chưa có câu trả lời.
