# S1-C360-03: Identity và Customer Profile Business Rules

## Phạm vi

Tài liệu này định nghĩa cách xác định canonical Customer Profile, phát hiện identity collision, xử lý lịch sử cập nhật và tạo audit evidence. Task 03 chỉ chốt rule và kết quả mong đợi; triển khai ingestion, Data Quality và quarantine thuộc `S1-DATA-01/02`.

## 1. Identity chính

- `Customer.id` của Team A là `customer_id` canonical và có mức ưu tiên cao nhất.
- Không tạo lại hoặc thay thế `customer_id` bằng email/phone.
- Email và phone chỉ là khóa phụ để phát hiện collision.
- Thứ tự đánh giá là `customer_id`, normalized email, normalized phone; email/phone không có quyền đổi ID.
- Record thiếu hoặc không parse được `customer_id` bị quarantine toàn bộ.
- Booking luôn liên kết theo `customer_id`; không chuyển booking giữa các Customer dựa trên email/phone.

## 2. Chuẩn hóa email

- Trim khoảng trắng đầu/cuối và chuyển lowercase.
- Không bỏ dấu chấm, `+tag` hoặc thay đổi ký tự bên trong local-part.
- Không tự sửa typo hoặc áp dụng rule riêng của Gmail/provider.
- Khoảng trắng bên trong, giá trị rỗng hoặc sai format là invalid.
- Email invalid không được dùng để phát hiện/matching identity.
- Giá trị raw được giữ trong snapshot để audit.

```text
" AN.NGUYEN@Example.COM " -> "an.nguyen@example.com"
"user+crm@example.com"    -> "user+crm@example.com"
" user @example.com "     -> invalid
```

## 3. Chuẩn hóa phone

- Trim khoảng trắng.
- Loại khoảng trắng, `-`, `.`, `(` và `)`.
- Chỉ giữ chữ số và tối đa một dấu `+` ở đầu.
- Chuyển prefix quốc tế `00` thành `+`.
- Giữ nguyên số `0` đầu của số nội địa.
- Không tự suy luận mã quốc gia.
- Giá trị rỗng, chứa chữ hoặc có dấu `+` sai cấu trúc là invalid.
- Phone invalid không được dùng để phát hiện/matching identity.
- Giá trị raw được giữ trong snapshot để audit.

```text
"091-234-5678"     -> "0912345678"
"0084 91 234 5678" -> "+84912345678"
"+84 91 234 5678"  -> "+84912345678"
```

`0912345678` và `+84912345678` chưa được coi là giống nhau khi chưa có country context được phê duyệt.

## 4. Khác customer_id, trùng email/phone

Nếu hai `customer_id` khác nhau có cùng email hoặc phone sau chuẩn hóa:

- Giữ hai Customer Profile riêng biệt.
- Không tự động merge.
- Không chuyển booking hoặc metric giữa hai Customer.
- Ghi nhận `identity_collision` và các `related_customer_ids`.
- Vô hiệu hóa contact value đó cho identity matching đến khi Team A xác nhận.
- Cả hai Profile vẫn được xuất theo `customer_id`.

Ngay cả khi email và phone đều giống nhau, vẫn không merge nếu chưa có xác nhận từ Team A. Nếu email trùng Customer A nhưng phone trùng Customer B, ghi nhận cả hai collision và giữ nguyên `customer_id` của record.

## 5. Nhiều record cùng customer_id

Các record cùng `customer_id` được coi là lịch sử cập nhật, không mặc định là duplicate.

- Record có `updated_at` mới nhất là ứng viên canonical.
- Thứ tự record trong API response không ảnh hưởng kết quả.
- Giá trị mới hợp lệ thay thế giá trị cũ.
- Raw record luôn được giữ để audit.

### Trong cùng batch

- Record có `updated_at` cũ hơn record canonical là `historical_record`.
- `historical_record` không phải lỗi Data Quality hoặc `stale_update`.
- Record mới nhất hợp lệ vẫn được chọn làm canonical.

### Giữa các lần ingest

- Chỉ gọi `stale_update` khi record ở lần ingest sau có `updated_at` thấp hơn Profile hiện hành và cố ghi đè Profile đó.
- Profile hiện hành không thay đổi.
- Audit ghi `old_updated_at`, `new_updated_at` và `action=ignored`.
- Phát hiện `stale_update` cần canonical state của lần chạy trước; pipeline hiện chưa persist state này.

## 6. Cùng customer_id và updated_at

Email, phone và name được so sánh sau chuẩn hóa. Field còn lại được so sánh theo typed/canonical value.

### Exact duplicate

Hai record là `exact_duplicate` khi raw và canonical values đều giống nhau.

- Chỉ giữ một record trong canonicalization.
- Ghi audit `exact_duplicate`.
- Không coi là conflict hoặc Data Quality error.

### Normalization equivalent

Raw values khác nhau nhưng toàn bộ canonical values giống nhau là `normalization_equivalent`.

- Không coi là conflict.
- Chỉ giữ một canonical record.
- Giữ raw difference trong snapshot/audit.

### Same timestamp conflict

Canonical values khác nhau là `same_timestamp_conflict`.

- Không chọn record đầu tiên hoặc cuối cùng.
- Nếu conflict ở timestamp mới nhất, quarantine nhóm Customer vì không xác định được canonical Profile.
- Nếu conflict chỉ ở timestamp cũ và có record mới hơn không mơ hồ, chọn record mới hơn và audit conflict cũ.

## 7. Cập nhật field

Các field theo dõi thay đổi:

```text
name
email
phone
gender
birthday
nationality
```

Rule cập nhật:

- Giá trị mới hợp lệ thay thế giá trị cũ.
- Giá trị mới là `null` và field cho phép null được coi là hiện hành, xóa giá trị cũ.
- Giá trị invalid không ghi đè giá trị hợp lệ cũ.
- Nếu không có giá trị hợp lệ trước đó, output field là `null`.
- Mọi thay đổi được audit với giá trị cũ, mới và timestamp.
- Email/phone invalid bị loại khỏi identity matching nhưng không làm mất Customer Profile khi `customer_id` hợp lệ.

## 8. Quarantine

### Field-level quarantine

Áp dụng cho email hoặc phone invalid:

- Không quarantine toàn bộ Customer.
- Giữ giá trị hợp lệ gần nhất; nếu không có thì xuất `null`.
- Ghi raw value, normalized value, lý do invalid và action.

### Record-level quarantine

Áp dụng khi:

- thiếu hoặc không parse được `customer_id`;
- record không parse được các field cấu trúc bắt buộc;
- có `same_timestamp_conflict` tại timestamp mới nhất;
- không thể xác định canonical record một cách tất định.

### Identity-match quarantine

Email/phone hợp lệ nhưng xuất hiện trên nhiều `customer_id` được vô hiệu hóa cho identity matching. Customer và Profile không bị quarantine toàn bộ.

## 9. Audit record

Mỗi event chứa tối thiểu:

```text
run_id
source_endpoint
detected_at
customer_id                 # nullable khi missing_customer_id
related_customer_ids
source_record_id hoặc row_identifier
event_type
event_category  # audit | ingestion_control | data_quality_issue
field
raw_value
normalized_value
old_value
new_value
old_updated_at
new_updated_at
action
reason
```

Các field không áp dụng cho event cụ thể được để `null`; không tự tạo giá trị giả.

## 10. Audit event và Data Quality issue

`event_category=audit`:

```text
historical_record
field_change
exact_duplicate
normalization_equivalent
```

`event_category=ingestion_control`:

```text
stale_update
```

`event_category=data_quality_issue`:

```text
invalid_email
invalid_phone
identity_collision
same_timestamp_conflict
missing_customer_id
invalid_structure
```

Data Quality Report có count riêng cho từng loại:

- `field_change`, `historical_record`, `exact_duplicate` và `normalization_equivalent` không được cộng vào tổng lỗi.
- `stale_update` là event kiểm soát ingest, không mặc định là dữ liệu lỗi.
- Tổng lỗi chỉ gồm Data Quality issue.
- Không dùng một `duplicate_customer_count` chung cho mọi record cùng `customer_id`.

## 11. Contract và validation boundary

### Implementation hiện tại

- `Customer.email` và `Customer.phone` dùng `str` theo response contract của Team A; validation chất lượng field diễn ra sau structural validation.
- `TeamAClient` validate envelope atomically và validate từng record; record lỗi được ghi vào `parse_errors` thay vì làm hỏng toàn bộ list.
- Ngoại lệ duy nhất ở tầng pipeline: nếu `/hotels` có bất kỳ record nào lỗi parse, `run_sprint1` dừng trước khi publish. Cách ly từng dòng vẫn đúng cho `/customers`, `/bookings` và `/transactions`.
- `run_sprint1()` lưu raw snapshot trước khi chạy identity resolution, giữ payload gốc để audit.
- `resolve_identities()` nhóm theo `customer_id`, chọn cohort `updated_at` mới nhất và quarantine conflict tại timestamp mới nhất.
- Email/phone invalid được field-level quarantine: giữ fallback hợp lệ gần nhất hoặc xuất `null`, không loại toàn bộ Customer hợp lệ.

### Luồng xử lý S1-DATA-01/02

```text
Team A payload
-> lưu raw snapshot
-> kiểm tra structural contract theo từng record
-> Data Quality validation
-> normalization
-> identity resolution
-> Customer Profile
```

Luồng trên là implementation hiện tại; persisted canonical state giữa các lần chạy và stale-update detection cross-run vẫn là giới hạn đã biết, không thuộc Sprint 1.

## 12. Kết quả bắt buộc

- Mỗi `customer_id` hợp lệ có tối đa một canonical Customer Profile.
- Cùng đầu vào luôn tạo cùng kết quả.
- Không có merge cross-ID tự động.
- Không chọn canonical record theo thứ tự xuất hiện.
- Mọi history, duplicate, conflict, collision và fallback đều có audit evidence.

## 13. Trường hợp kiểm thử tối thiểu

| Trường hợp | Canonical result | Audit/DQ | Action |
|---|---|---|---|
| Cùng ID, record mới hơn thay đổi field hợp lệ | Record mới | `field_change` | Replace field |
| Cùng batch, record cũ hơn | Record mới nhất | `historical_record` | Keep history |
| Lần ingest sau gửi record cũ | Profile hiện hành | `stale_update` | Ignore update |
| Cùng ID/timestamp, raw và canonical giống nhau | Giữ một record | `exact_duplicate` | Deduplicate |
| Cùng ID/timestamp, raw khác nhưng canonical giống | Giữ một record | `normalization_equivalent` | Deduplicate, audit raw |
| Cùng ID/timestamp mới nhất, canonical khác | Không có Profile | `same_timestamp_conflict` | Quarantine nhóm |
| Conflict ở timestamp cũ, có record mới hơn rõ ràng | Record mới hơn | `same_timestamp_conflict` | Audit conflict cũ |
| Khác ID, cùng normalized email | Giữ hai Profile | `identity_collision` | Disable email matching |
| Khác ID, cùng normalized phone | Giữ hai Profile | `identity_collision` | Disable phone matching |
| Email trùng A, phone trùng B | Giữ ID hiện tại | Hai `identity_collision` | Không merge |
| Email/phone mới invalid, có giá trị hợp lệ cũ | Giữ giá trị cũ | `invalid_email`/`invalid_phone` | Field quarantine |
| Email/phone invalid, chưa có giá trị hợp lệ | Field `null` | `invalid_email`/`invalid_phone` | Field quarantine |
| Field nullable đổi thành `null` | Giá trị hiện hành là `null` | `field_change` | Clear old value |
| Thiếu `customer_id` | Không có Profile | `missing_customer_id` | Record quarantine |
| Record không parse được cấu trúc | Không có Profile | `invalid_structure` | Record quarantine |

## Handoff

- `S1-DATA-01`: bảo toàn raw payload và validation theo từng record.
- `S1-DATA-02`: implement normalization, field validation, identity resolution và quarantine.
- `S1-DATA-05`: phát hành audit counts và Data Quality Report theo taxonomy trên.
