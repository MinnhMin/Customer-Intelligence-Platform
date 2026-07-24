# Team B API Contract

## Mục đích

Bộ tài liệu này là bản thiết kế API giả để Team B phát triển giao diện và chuẩn bị tích hợp trước khi backend thật hoàn thành.

## Thành phần

- `openapi.yaml`: tài liệu Swagger/OpenAPI chính.
- `mock-data/customers.json`: dữ liệu giả Customer.
- `mock-data/hotels.json`: dữ liệu giả Hotel.
- `mock-data/bookings.json`: dữ liệu giả Booking.
- `mock-data/transactions.json`: dữ liệu giả Transaction, tùy chọn.

## Cách xem Swagger

1. Mở https://editor.swagger.io/
2. Xóa nội dung mẫu.
3. Copy toàn bộ nội dung trong `openapi.yaml` và dán vào bên trái.
4. Swagger UI sẽ hiển thị các API ở bên phải.

## Response format chung

```json
{
  "success": true,
  "message": "Thành công",
  "data": {}
}
```

Response lỗi:

```json
{
  "success": false,
  "code": "RESOURCE_NOT_FOUND",
  "message": "Không tìm thấy dữ liệu",
  "data": null
}
```

## API chính

### Customer

- `GET /customers`
- `POST /customers`
- `GET /customers/{customer_id}`
- `PUT /customers/{customer_id}`

### Hotel

- `GET /hotels`
- `POST /hotels`
- `GET /hotels/{hotel_id}`
- `PUT /hotels/{hotel_id}`

### Booking

- `GET /bookings`
- `POST /bookings`
- `GET /bookings/{booking_id}`
- `PATCH /bookings/{booking_id}/status`

### Transaction — optional

- `GET /transactions`
- `POST /transactions`
- `GET /transactions/{transaction_id}`

## Lưu ý

Đây là API contract và mock data. Chưa có backend hoặc database chạy thật.
Các tên trường, endpoint và trạng thái cần được Team B review trước khi chốt.
