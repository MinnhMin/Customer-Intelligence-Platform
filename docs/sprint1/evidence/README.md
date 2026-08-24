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
- Manifest có `api_prefix`, là string, và nằm trong allowlist prefix được duyệt.
- Manifest có `base_url` là origin thuần: có scheme `http`/`https`, không path, không query,
  không fragment, không userinfo.
- Receipt khớp schema strict; field lạ bị từ chối.
- Working tree sạch, để commit ghi trong receipt đúng là code đã chạy.

`failed > 0` **không** làm writer từ chối. Receipt phản ánh đúng kết quả đọc và parse; nó
không tự nhận dữ liệu sạch.

## Route đã gọi: origin, prefix, endpoint logic

Khối `source` của receipt tách đường dẫn thành ba phần, không gộp thành một URL:

| Field | Là gì | Ví dụ |
|---|---|---|
| `source.base_url` | **Chỉ origin** — scheme và host, không version, không path, không query | `https://edp-main-lz6pa4z6iq-as.a.run.app` |
| `source.api_prefix` | **Route prefix thực tế** mà lần chạy đó ghép vào trước mỗi endpoint. Rỗng nghĩa là nguồn phục vụ ngay ở root | `/api/v1` |
| khóa của `source.endpoints` | **Logical path**, giữ nguyên tên nghiệp vụ, không đổi theo prefix | `/customers` |

Ghép lại ra request path đã gọi:

```text
https://edp-main-lz6pa4z6iq-as.a.run.app + /api/v1 + /customers
= https://edp-main-lz6pa4z6iq-as.a.run.app/api/v1/customers
```

Vì sao cần field riêng: `base_url` chỉ nói origin và khóa endpoint luôn là logical path, nên
trước đây **không có gì trong receipt** cho biết lần chạy gọi `/customers` hay
`/api/v1/customers`. `api_prefix` đóng đúng khoảng trống đó — và chỉ khoảng trống đó.

**Prefix rỗng là một giá trị, không phải thiếu dữ liệu.** Fixture và mock local phục vụ bốn
endpoint ngay ở root, nên receipt ghi `""` một cách tường minh.

**Đọc từ manifest đã publish, không từ cấu hình hiện tại.** Writer lấy `api_prefix` trong
`manifest.json` của chính source run được mô tả; nó không đọc `.env`, không đọc `Settings`
và không hỏi client đang tồn tại lúc ghi receipt. Cấu hình hôm nay không phải bằng chứng
cho lần chạy hôm qua. Hệ quả: một source run publish **trước** khi manifest có field này
thì không tạo được receipt — writer báo lỗi rõ ràng thay vì đoán prefix.

**Prefix được duyệt theo allowlist, không theo hình dạng.** Receipt chỉ ghi được một trong
hai giá trị:

| Prefix | Nghĩa |
|---|---|
| `""` | Nguồn phục vụ ngay ở root — fixture và mock local |
| `/api/v1` | Route versioned của Team A live |

Lý do dùng allowlist thay vì luật hình dạng ("bắt đầu bằng `/`, không chứa từ khóa credential"):
luật hình dạng vẫn nhận mọi chuỗi tuỳ ý. Một API key bị dán nhầm thành `/9f2c41ab7d6e...`
không chứa chữ `secret` hay `apikey` nào, sẽ lọt qua và nằm vĩnh viễn trong một artifact đã
commit. Allowlist thì quyết định được và không lách được.

**Thêm prefix mới là một thay đổi có chủ đích**, không phải cấu hình: sửa
`ALLOWED_API_PREFIXES` trong
[`src/customer_intelligence/clients/team_a.py`](../../../src/customer_intelligence/clients/team_a.py)
— danh sách sống ở client vì đó là cổng chặn sớm nhất; writer chỉ import lại đúng danh sách
đó — rồi thêm test cho giá trị mới và cập nhật bảng trên. Writer cũng từ chối khi thiếu field
hoặc field không phải string.

**Chặn ở hai nơi, và nơi quan trọng hơn là nơi sớm hơn.** `TeamAClient` từ chối **khởi tạo**
khi `TEAM_A_API_PREFIX` không nằm trong allowlist, nên một key dán nhầm dừng ngay tại đó:
không request nào được gửi đi kèm nó trong URL, và `manifest.json` của lần chạy cũng không
ghi được nó. Writer kiểm lại một lần nữa khi đọc manifest — không thừa: manifest là file trên
đĩa, còn receipt thì vĩnh viễn, nên writer xác thực thứ nó đọc thay vì tin rằng file đó do
đúng code sinh ra.

Thông báo lỗi **không in lại giá trị bị từ chối**: chính giá trị đó có thể là secret cần chặn,
mà lỗi thì ra console và thường vào cả log.

**`base_url` phải là origin thuần**, và cũng được chặn sớm như prefix: `TeamAClient` từ
chối khởi tạo với base URL có path, query, fragment, userinfo (`https://user:pass@host`)
hay scheme khác `http`/`https` — kể cả khi client httpx được inject từ ngoài. Writer kiểm
lại cùng luật đó khi đọc manifest và ghi lại dưới dạng `scheme://host` đã chuẩn hóa. Lý do: receipt tuyên bố request path = `base_url` +
`api_prefix` + endpoint. Nếu base_url tự mang path thì phép cộng đó mơ hồ — version nằm ở
origin hay ở prefix? — còn userinfo thì đưa thẳng credential vào artifact vĩnh viễn. Thông báo
lỗi cũng không in lại base_url vì lý do đó.

**Prefix không đổi giới hạn của receipt.** Nó cho biết route nào đã được gọi, **không** nói
gì thêm về việc bốn nguồn có mô tả cùng một thời điểm hay không — `claim` vẫn là
`source_read_complete_not_point_in_time_snapshot`.

## Cấm tuyệt đối trong receipt

Không raw payload, không nội dung response, không văn bản exception. Không email, số điện
thoại, tên hiển thị, ngày sinh hay bất kỳ trường nào của customer/hotel. Không API key,
header `Authorization`, cookie hay bất kỳ header nào khác. Không query string.

Cưỡng chế bằng schema `extra="forbid"` chứ không bằng bộ lọc: mọi field đều được chọn theo
tên, nên một field mới thêm vào manifest **không thể** tự lọt vào receipt.

Phần chất lượng dữ liệu trong receipt chỉ là **số tổng hợp**: trạng thái, các count, và số
lượng theo từng loại vấn đề. Danh sách `examples` của Data Quality Report — nơi chứa audit
event nguyên vẹn kèm giá trị thô — không bao giờ được sao chép sang.

## Receipt hiện có

| Source run | Receipt |
|---|---|
| `20260824T041940Z-9f58f1ce` | [team_a_source_read.json](20260824T041940Z-9f58f1ce/team_a_source_read.json) |

Đây là lần đọc nguồn live đầu tiên được ghi nhận: gọi Team A qua origin live cộng
`/api/v1`, đủ bốn endpoint nguồn, Data Quality `COMPLETE`, và không chứa PII, raw payload
hay secret. `claim` của nó vẫn là `source_read_complete_not_point_in_time_snapshot` — đọc
đủ, **không** phải ảnh chụp nhất quán.

Con số trong receipt thuộc về lần chạy đó. Đừng chép ra tài liệu khác làm giá trị kỳ
vọng: một lần chạy sau sẽ ra số khác mà không có gì sai cả.

Mỗi lần chạy live tiếp theo là một quyết định vận hành riêng, không phải một phần của việc
phát triển, và sinh thêm một thư mục `<source_run_id>` cạnh thư mục trên.
