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

Tham số path (`customer_id`, `hotel_id`, `booking_id`, `transaction_id`, `payment_method_id`) đều là `integer` bắt buộc. Các list endpoint hiện không có filter hoặc phân trang. Team B lấy toàn bộ danh sách rồi xử lý nội bộ.

Response dùng chung envelope:

```json
{"success": true, "message": "OK", "data": []}
```

`success` mặc định `true`, `message` mặc định `"OK"`. `data` luôn nullable: list endpoint trả `list[XRead]` hoặc `null`, endpoint đơn lẻ trả `XRead` hoặc `null`. Lỗi validation `422` dùng schema `HTTPValidationError` (`detail[]` gồm `loc`, `msg`, `type`, `input`, `ctx`), và chỉ khai báo trên các operation có request body hoặc tham số path.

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
- Kế hoạch filter/phân trang khi dữ liệu production tăng.
- `Booking.promotion_id` trỏ tới thực thể nào? Contract không có endpoint hay schema Promotion, nên Team B hiện không giải mã được giá trị này và không dùng được cho phân tích khuyến mãi.
- `Transaction.payment_method` là string tự do trong khi tồn tại resource `/payment-methods`. Giá trị của field này có bắt buộc khớp `PaymentMethod.name` không, và có bảng giá trị hợp lệ cố định không?
- Pattern decimal string của `Booking.total_amount` và `Transaction.amount` cho phép dấu âm. Giá trị âm có phải trạng thái hợp lệ (ví dụ điều chỉnh, hoàn tiền) hay là dữ liệu lỗi?
- Contract không khai báo unique cho `Customer.id`, `email`, `phone`. Team A có bảo đảm ba field này duy nhất ở tầng database không?
