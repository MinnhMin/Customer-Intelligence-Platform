# Bằng chứng đọc nguồn Team A

Thư mục này chứa **receipt** của những lần Sprint 1 đọc dữ liệu thật từ Team A. Mỗi
receipt là một bản ghi nhỏ, vĩnh viễn: vào ngày đó, Team B đã gọi bốn endpoint nguồn và
nhận về bao nhiêu row, với thời điểm và mã trạng thái của từng lần gọi.

Tài liệu này viết cho cả người ngoài nhóm. Nếu chỉ cần một câu: đây là bằng chứng
**đã đọc xong nguồn**, không phải bằng chứng dữ liệu nhất quán tại một thời điểm.

## Receipt chứng minh gì, và không chứng minh gì

| Chứng minh | Không chứng minh |
|---|---|
| Bốn endpoint nguồn đều đã được đọc | Bốn endpoint mô tả **cùng một thời điểm** của dữ liệu Team A |
| Số row nhận được, parse được và lỗi parse của từng endpoint | Dữ liệu sạch hoặc đã qua kiểm tra nghiệp vụ |
| Thời điểm, thời lượng, mã HTTP của từng request | Ai là người gọi |
| Checksum của raw snapshot từng endpoint | Team C đã xác nhận bất cứ điều gì |

Điểm đầu tiên trong cột phải là quan trọng nhất. Một lần đọc nhiều trang có thể vắt qua
hai trạng thái khác nhau của nguồn, và **không có cách nào để phía client phát hiện**.
Vì vậy field `claim` trong receipt ghi thẳng:
`source_read_complete_not_point_in_time_snapshot`.

Muốn gọi nó là bằng chứng **snapshot nhất quán** thì cần Team A cam kết cơ chế snapshot
consistency (snapshot isolation, cursor ổn định, hoặc tương đương) — xem câu hỏi đang mở
trong [Team A Contract và Data Dictionary](../vuong020304/team_a_contract_data_dictionary.md).

## Quy ước

| Hạng mục | Quyết định |
|---|---|
| Đường dẫn | `docs/sprint1/evidence/<source_run_id>/team_a_source_read.json` |
| Schema version | `1.0`, ghi trong chính receipt |
| Owner | Vai trò **Team B pipeline owner** |
| Retention | **Vĩnh viễn** trong lịch sử Git. Receipt đã khử PII và secret nên không có lý do phải xóa |
| Phê duyệt | **Không có duyệt tay.** Receipt chỉ được tạo khi toàn bộ kiểm tra tự động đạt |
| Ghi đè | Không bao giờ. Receipt trùng `source_run_id` làm lệnh dừng với lỗi rõ ràng |

## Receipt là opt-in

Lần chạy Sprint 1 bình thường **không** sinh receipt; nó chỉ giữ telemetry trong manifest
của source run. Receipt chỉ xuất hiện khi được yêu cầu tường minh, bằng **cả hai** cờ:

```powershell
customer-intelligence run-sprint1 --as-of-date YYYY-MM-DD --write-source-read-evidence --evidence-root docs/sprint1/evidence
```

Thiếu một trong hai cờ thì lệnh báo lỗi và không ghi gì. Đây là cố ý: yêu cầu tạo một
artifact vĩnh viễn mà không nói rõ nơi lưu là loại nửa vời dễ sinh ra file nằm ở chỗ
không ai nhìn tới.

Chỉ `SPRINT1_SOURCE_MODE=live` mới tạo được receipt. Một lần chạy `fixture` hay `backtest`
không hề chạm tới Team A, nên một artifact mang tên "Team A source read" sẽ là tuyên bố
sai; writer từ chối thẳng.

## Kiểm tra tự động trước khi receipt được ghi

Không có bước duyệt tay, nên các kiểm tra này là toàn bộ điều kiện:

- Lần chạy đã publish: manifest, Customer Dataset, Feature Dataset và Data Quality Report
  đều có trên đĩa.
- Đủ bốn endpoint logic trong ingestion counts, telemetry và checksum.
- Mọi request trong receipt có mã trạng thái 2xx.
- Tổng `received_rows` của telemetry khớp `received` của ingestion counts, từng endpoint.
- Mỗi endpoint thỏa `received == parsed + failed`.
- Receipt khớp schema strict; field lạ bị từ chối.
- Working tree sạch, để commit ghi trong receipt đúng là code đã chạy.

`failed > 0` **không** làm writer từ chối. Receipt phản ánh đúng kết quả đọc và parse; nó
không tự nhận dữ liệu sạch.

## Cấm tuyệt đối trong receipt

Không raw payload, không nội dung response, không văn bản exception. Không email, số điện
thoại, tên hiển thị, ngày sinh hay bất kỳ trường nào của customer/hotel. Không API key,
header `Authorization`, cookie hay bất kỳ header nào khác. Không query string.

Cưỡng chế bằng schema `extra="forbid"` chứ không bằng bộ lọc: mọi field đều được chọn theo
tên, nên một field mới thêm vào manifest **không thể** tự lọt vào receipt.

Phần chất lượng dữ liệu trong receipt chỉ là **số tổng hợp**: trạng thái, các count, và số
lượng theo từng loại vấn đề. Danh sách `examples` của Data Quality Report — nơi chứa audit
event nguyên vẹn kèm giá trị thô — không bao giờ được sao chép sang.

## Thư mục này hiện đang trống

Chưa có receipt nào. Receipt đầu tiên chỉ xuất hiện sau một lần chạy live thật, và lần
chạy đó là một quyết định vận hành riêng, không phải một phần của việc phát triển.
