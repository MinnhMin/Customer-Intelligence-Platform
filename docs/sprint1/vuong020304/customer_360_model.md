# S1-C360-02: Customer 360 Model

## Mục tiêu

Customer Dataset có một Customer Profile cho mỗi `Customer.id` hợp lệ, kể cả Customer chưa có Booking. Profile chứa thông tin hồ sơ đã chuẩn hóa; dữ liệu nguồn nguyên bản được giữ trong raw snapshot.

Customer Profile và Customer Feature Dataset là hai dataset riêng, liên kết bằng `customer_id`.

## Customer Profile

| Field | Kiểu JSON | Nullable | Nguồn Team A | Xử lý |
|---|---|---:|---|---|
| `customer_id` | integer | Không | `CustomerRead.id` | Giữ nguyên canonical ID |
| `name` | string | Không | `CustomerRead.full_name` | Loại khoảng trắng thừa |
| `email` | string | Nguồn: Không; Output: Có sau DQ | `CustomerRead.email` | Trim và chuyển lowercase; invalid dùng fallback hợp lệ hoặc xuất `null` |
| `phone` | string | Nguồn: Không; Output: Có sau DQ | `CustomerRead.phone` | Loại ký tự định dạng không cần thiết; invalid dùng fallback hợp lệ hoặc xuất `null` |
| `gender` | string | Có | `CustomerRead.gender` | Giữ giá trị nguồn |
| `birthday` | string `YYYY-MM-DD` | Có | `CustomerRead.date_of_birth` | Đổi tên và xuất ISO date |
| `nationality` | string | Có | `CustomerRead.nationality` | Giữ giá trị nguồn |
| `created_at` | ISO 8601 string | Không | `CustomerRead.created_at` | Giữ thời gian nguồn |
| `updated_at` | ISO 8601 string | Không | `CustomerRead.updated_at` | Giữ thời gian nguồn |

Profile nhận Customer đã qua structural validation. Tất cả chín field luôn xuất hiện trong JSON. `gender`, `birthday`, `nationality` nullable theo source contract; `email` và `phone` bắt buộc ở source nhưng có thể thành `null` ở output sau field-level Data Quality quarantine nếu invalid và không có fallback hợp lệ.

## Quy tắc Profile

- `customer_id` không được tạo lại hoặc thay thế bằng email/phone.
- Customer hợp lệ vẫn có Profile khi chưa có Booking.
- Không xác định được `customer_id` thì không thể tạo Profile.
- Profile không có field `status`, metrics, segment, score hoặc recommendation.
- Thời gian chạy pipeline nằm trong manifest, không ghi đè `created_at` hoặc `updated_at` nguồn.

Task 02 không quyết định cách xử lý Customer có field lỗi. Validation, cleaning, giữ Customer với field `null` hoặc quarantine thuộc `S1-DATA-02` đến `S1-DATA-05`.

## Ví dụ ánh xạ

Customer nguồn:

```json
{
  "id": 5,
  "full_name": "Yuki Tanaka",
  "email": "yuki.tanaka@seed.internal",
  "phone": "0910000005",
  "date_of_birth": "1992-09-30",
  "gender": null,
  "nationality": "Japanese",
  "created_at": "2026-07-23T00:00:00Z",
  "updated_at": "2026-07-23T00:00:00Z"
}
```

Customer Profile:

```json
{
  "customer_id": 5,
  "name": "Yuki Tanaka",
  "email": "yuki.tanaka@seed.internal",
  "phone": "0910000005",
  "gender": null,
  "birthday": "1992-09-30",
  "nationality": "Japanese",
  "created_at": "2026-07-23T00:00:00+00:00",
  "updated_at": "2026-07-23T00:00:00+00:00"
}
```

## Quan hệ với Feature Dataset

```text
Customer Profile.customer_id = Customer Feature Dataset.customer_id
```

Mỗi Customer Profile có một dòng Feature Dataset. Customer không có Booking trong Booking Count Scope vẫn có dòng feature với count bằng `0` và các metric không xác định bằng `null`, theo định nghĩa ở `S1-ANL-01`.

## Phạm vi triển khai

`build_customer_dataset()` hiện thực mapping cho Customer hợp lệ. Xử lý field nguồn không hợp lệ được bổ sung ở `S1-DATA-02`; Task 02 chỉ chốt model và schema đầu ra.

## Ranh giới với S1-C360-03

Task 02 chỉ định nghĩa schema và mapping. Task này không:

- merge hoặc quarantine Customer duplicate;
- quyết định precedence của `customer_id`, email hoặc phone;
- xử lý conflict giữa các field profile;
- coi `canonical_customers()` là Identity Business Rule hoàn chỉnh.

Các quyết định đó thuộc `S1-C360-03`.
