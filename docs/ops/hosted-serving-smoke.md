# Hosted serving smoke: xác minh API v1 phục vụ qua HTTPS công khai

Quy trình **opt-in**, chạy tay, xác minh API đang deploy trả `200` trên ba route v1 khi request
đi ra **hostname HTTPS công khai**, qua reverse proxy, rồi quay lại API.

## Nó chứng minh gì, và không chứng minh gì

**Chứng minh:** deployment đang chạy, reverse proxy định tuyến đúng, và serving runtime đọc
được artifact từ S3/live run — vì ba route v1 chỉ trả `200` khi snapshot đã publish và qua
được kiểm digest + lineage.

**Không chứng minh:** có consumer bên ngoài nào đó đã gọi API. Request xuất phát **từ bên
trong** deployment. Đây là điểm dễ đọc nhầm nhất, nên mọi receipt đều mang nguyên câu này:

> Request xuất phát từ API container nhưng đi qua hostname HTTPS/Caddy công khai. Kết quả
> chứng minh deployment, reverse proxy và serving runtime đang hoạt động với artifact S3/live
> run. Nó không chứng minh một consumer bên ngoài như Team C đã gọi API.

**Đây không phải Team C evidence.** Team C evidence phải do Team C tạo ra từ môi trường của
họ. Cũng không phải source-read evidence (xem `docs/sprint1/evidence/`), và không nói gì về
tính đúng của số liệu trong snapshot.

## Caller context

| | |
|---|---|
| Request phát từ | Bên trong deployment (API container), qua `docker exec` — và được **phát hiện**, không phải khai báo |
| Đi qua | Hostname HTTPS công khai + reverse proxy |
| Đến | Chính API đang deploy |
| Chứng minh được | Deployment, proxy, serving runtime |
| Không chứng minh được | Có caller bên ngoài, hay contract được bên thứ ba chấp nhận |

## Một cạm bẫy định tuyến

Reverse proxy chuyển `/v1/*` sang API, nhưng **mọi path không khớp đều rơi về Dashboard**.
Nghĩa là gọi `/health` trên hostname công khai sẽ chạm **Dashboard**, và có thể trả `200` trong
khi API đã chết — một kết quả pass hoàn toàn sai.

Health của API nằm dưới prefix mà proxy strip, nên mặc định công cụ dùng `--health-path
/api/health`. Đừng đổi nếu không hiểu rõ layout proxy.

## Kiểm những gì

| Bước | Yêu cầu |
|---|---|
| `--health-path` (mặc định `/api/health`) | `200` |
| `/v1/customer/{id}/summary` | `200` |
| `/v1/customer/{id}/recommendation` | `200` |
| `/v1/customer/{id}/insight` | `200` |
| Envelope | Có đủ `data`, `meta`, `error`; `error` phải `null` |
| `meta` | Có đủ `as_of_date`, `data_version`, `rule_version`, `request_id` theo OpenAPI |
| `meta.request_id` | Không rỗng |
| `data` | Có đủ field bắt buộc của từng route theo OpenAPI |

**Cố ý không kiểm giá trị nghiệp vụ**: không ghim score, segment, recommendation code, hay
ngày tháng của snapshot. Những thứ đó đổi mỗi lần publish; ghim chúng sẽ biến một lần
republish bình thường thành smoke fail. Công cụ chỉ kiểm *hình dạng* mà contract công bố.

## Chạy (sau khi tool đã merge và deploy)

Chỉ có **một** cách được hỗ trợ để tạo receipt: qua wrapper.

```bash
sudo scripts/hosted-serving-smoke.sh   --host-receipt-dir <THƯ_MỤC_MỚI_TRÊN_HOST>   --base-url https://<HOSTNAME_CÔNG_KHAI>   --customer-id <ID>
```

Wrapper làm ba việc mà module không tự làm được:

1. **Chạy `docker exec` vào API container** — đây là thứ khiến provenance trong receipt là
   thật. Module **không** nhận cờ khai caller context; nó **tự phát hiện**: tiến trình có
   đang ở trong container không, và API key có nằm trong environment của container đó không.
   Cả hai đều không phải bằng chứng tuyệt đối trước một người có root — không có tín hiệu
   in-process nào là — nhưng cả hai **không thể** cùng đúng khi chạy từ shell trên host, và
   đó chính là nhầm lẫn cần chặn.
2. **Lấy image từ `docker inspect`**, không phải từ thứ người chạy gõ vào. Wrapper **từ chối**
   `--image-ref` và `--receipt-dir` nếu người dùng truyền vào.
3. **Copy receipt ra host.** API container chỉ mount `/data`, nên một đường dẫn như
   `docs/ops/evidence` viết bên trong container sẽ rơi vào filesystem của image và **biến mất
   khi container được tạo lại**. Wrapper ghi vào thư mục tạm trong container, `docker cp` ra
   `--host-receipt-dir`, rồi dọn thư mục tạm bằng `trap`.

Quy tắc không ghi đè áp dụng ở **cả hai nơi**: module từ chối nếu receipt đã tồn tại trong
container, và wrapper tạo thư mục đích trên host bằng `mkdir` **không** `-p` — thất bại ngay
và atomically nếu thư mục đã có. Kiểm `-e` rồi mới tạo là TOCTOU: hai lượt chạy song song có
thể cùng qua check rồi một `docker cp` ghi đè receipt của lượt kia. Smoke fail thì `trap` chỉ
xóa thư mục **khi còn rỗng**.

Gọi module trực tiếp vẫn kiểm được deployment, nhưng caller context sẽ là `unverified` và
**không thể** tạo receipt — không có cờ nào để tự nhận `api-container-exec`:

```bash
python -m customer_intelligence.ops.hosted_serving_smoke   --base-url https://<HOSTNAME_CÔNG_KHAI> --customer-id <ID>   --confirm-hosted-serving-smoke
```

`--base-url` phải là **HTTPS origin thuần**: không userinfo, không query, không fragment,
không path, port hợp lệ. HTTP bị từ chối vì request mang API key.

### API key

Đọc từ `CUSTOMER_INTELLIGENCE_API_KEY` trong environment của container, hoặc từ
`--runtime-env-file`. **Không bao giờ** truyền qua tham số dòng lệnh. Lưu ý: key đọc từ file
**không** đủ để tính là provenance API-container — đường đó cho ra `unverified`.

## Snapshot nào đã phục vụ

Receipt ghi `as_of_date`, `data_version`, `rule_version` lấy từ `meta` — đây là **field
contract**, không phải PII và không phải giá trị nghiệp vụ. `as_of_date` được **parse và
chuẩn hóa** về đúng `YYYY-MM-DD` mà OpenAPI khai (`format: date`); `20260824` hay `2026-8-24`
bị từ chối, vì receipt giữ giá trị này lâu dài và một provenance không so được với bản ghi
khác thì vô dụng. Không có chúng thì receipt nói
"đang phục vụ artifact S3/live run" mà không ai kiểm được là bản nào.

Hai ràng buộc kèm theo: cả ba phải **không rỗng** thì mới pass, và **cả ba route phải báo
cùng một bộ** — khác nhau nghĩa là runtime đổi snapshot giữa chừng, và một receipt nêu bất kỳ
bản nào cũng sẽ sai với toàn bộ lần chạy.

Vẫn **không** ghim trước giá trị nào: công cụ không biết và không cần biết snapshot nào đang
publish.

## Receipt

Chỉ ghi khi **toàn bộ** assertion pass, theo schema strict (`extra="forbid"`), và **không ghi
đè**: thư mục đã có receipt thì lệnh từ chối. Mỗi lần chạy dùng thư mục mới.

Chỉ chứa: `schema_version`, `type`, `claim`, `limitation`, `is_not`, `generated_at`,
`caller_context`, `transport`, `entrypoint`, `image_ref` (bắt buộc, lấy từ `docker inspect`),
`health` (path + status),
`snapshot` (`as_of_date`, `data_version`, `rule_version`), `routes` (route template, status,
request ID, hai cờ cho biết field bắt buộc có đủ không), `result`.

**Không chứa**: response body, raw payload, tên khách, email, phone, API key, tên header
credential, bucket, prefix, endpoint nội bộ, hostname. Hostname cố ý không ghi — nó thuộc môi
trường người vận hành, không thuộc repository.

## Lỗi được khử thông tin

Lỗi kết nối và lỗi HTTP không bao giờ hiện ra dưới dạng traceback thô. Thông báo chỉ nêu path
và điều đã sai; không hostname, không port, không tên thư viện HTTP client, không API key.

## Giới hạn còn lại

- **Đã chạy và PASS trên deployment.** Receipt mới nhất là
  `docs/ops/evidence/hosted-smoke-20260826T051104Z/hosted_serving_smoke.json`: `/api/health`
  và ba route v1 đều trả `200`, với `as_of_date = 2026-08-26`, `data_version = sprint1`,
  `rule_version = 1.0`. Đây là một quan sát tại thời điểm tạo receipt, không phải cam kết
  rằng lần gọi sau sẽ phục vụ cùng snapshot.
- Không thay thế được Team C evidence.
- Không kiểm tính đúng của số liệu, chỉ kiểm hình dạng contract.
- Không nằm trong CI: đây là thao tác vận hành có chủ đích, không phải test tự động.
- **Không commit** hostname thật, API key, bucket, prefix hay nội dung `.env` vào repository.
