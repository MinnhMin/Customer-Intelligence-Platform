# Phân tích API Team A

Nguồn contract: `team-b-api-contract/openapi.yaml`.

## API dùng trong Sprint 1

```text
GET /api/v1/customers?page=1&limit=100
GET /api/v1/hotels?page=1&limit=100
GET /api/v1/bookings?page=1&limit=100
```

Response dùng envelope `success`, `message`, `data`; danh sách nằm trong `data.items` và có `page`, `limit`, `total`.

Transaction là API tùy chọn, chưa dùng để tính doanh thu Sprint 1. `total_revenue` lấy từ `booking.total_amount` của booking không bị hủy.

## Điểm cần Team A xác nhận

- `gender` và `birthday` chưa xuất hiện trong Customer contract.
- Quy tắc nghiệp vụ cuối cùng cho booking `pending`, `confirmed`, `cancelled`, `completed`.
- Contract mock hiện là thiết kế, chưa có backend chạy thật.
