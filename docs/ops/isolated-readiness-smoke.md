# Isolated readiness smoke: xác minh `409 DATA_NOT_READY` trên S3 thật

Quy trình **opt-in**, chạy tay, xác minh một container API thật trả đúng `409 DATA_NOT_READY`
khi remote store **chưa từng** publish pointer.

Không tạo, không sửa, không xóa tài nguyên AWS nào. Bucket cô lập và quyền IAM là **điều kiện
có sẵn**, do người có quyền tạo trước; công cụ này chỉ đọc.

## Vì sao phải có bucket cô lập rỗng

Trạng thái cần kiểm là "chưa publish lần nào". Có bốn cách tạo ra nó, ba cách đầu đều tấn công
hệ thống đang chạy:

| Cách | Vấn đề |
|---|---|
| Xóa `published/current.json` của production | **Bị cấm và gây gián đoạn thật.** Bucket policy Deny xóa; nếu bằng cách nào đó xóa được thì mọi route dữ liệu ngừng phục vụ cho tới khi khôi phục. Bucket bật versioning thì người có quyền vẫn khôi phục được — nhưng đó là một sự cố phải xử lý, không phải một bước test |
| Đổi `ARTIFACT_PREFIX` của production | API production trỏ sang chỗ trống → downtime thật để lấy một dòng log |
| Tạm gỡ quyền đọc của runtime | Cho ra **`500`**, không phải `409`. Đây là ca lỗi khác hẳn — xem bảng dưới |
| **Bucket riêng, rỗng, chưa có pointer** | Đạt đúng trạng thái cần kiểm, production không bị đụng tới |

Chỉ cách thứ tư được chấp nhận. Công cụ **từ chối chạy** nếu bucket đích trùng bucket
production, hoặc nếu prefix trùng prefix production.

**Không dùng lại bucket cũ từng chứa `raw/`.** Bucket phải rỗng. Runtime không có `ListBucket`
nên nó không thể tự kiểm điều này — đây là trách nhiệm của người chuẩn bị hạ tầng.

## Ranh giới cần nhớ: cái gì ra `409`, cái gì ra `500`

| Trạng thái store | Kết quả | Vì sao |
|---|---|---|
| Không có pointer (`NoSuchKey` trên `published/current.json`) | **`409 DATA_NOT_READY`** | Chưa publish lần nào là trạng thái bình thường, chờ được |
| Không có bucket (`NoSuchBucket`), sai tên, sai endpoint | `500 INTERNAL_ERROR` | Sai cấu hình triển khai, chờ không giải quyết được |
| Access denied | `500 INTERNAL_ERROR` | Lỗi IAM, không được giấu dưới status trông như chờ đợi |
| Pointer có nhưng thiếu object nó khai | `500 INTERNAL_ERROR` | Snapshot hỏng |
| Checksum hoặc lineage sai | `500 INTERNAL_ERROR` | Dữ liệu không đáng tin |

`/health` trả `200` trong **mọi** trường hợp trên: nó là liveness probe, không phụ thuộc
object storage.

Hệ quả cho lần chạy này: nếu nhận `500`, **đừng** coi là "gần đúng". Nó nghĩa là bucket chưa
tồn tại, IAM chưa cấp, hoặc endpoint sai — sửa hạ tầng rồi chạy lại. Chi tiết ranh giới:
[AWS artifact store](aws-artifact-store.md).

## Precondition hạ tầng

1. Bucket **riêng, private, rỗng**, block public access, **không** có `published/current.json`.
2. Prefix riêng, khác prefix production.
3. Runtime EC2 được cấp `s3:GetObject` **hẹp** cho đúng key pointer trong bucket cô lập:
   `arn:aws:s3:::<BUCKET>/<PREFIX>/published/current.json`.
   **Không** cần `ListBucket`, **không** cần `PutObject`, **không** cần `DeleteObject`.
4. Image API cần kiểm đã có sẵn trên host.
5. File env runtime có `CUSTOMER_INTELLIGENCE_API_KEY`.

Không có bước nào yêu cầu sửa policy production, và quy trình này không được phép sửa.

## Chạy

Docker trên EC2 này cần `sudo`. Dùng **`sudo` thường, không phải `sudo -E`**: tên container
được sinh *bên trong* script vốn đã chạy dưới sudo, nên tiến trình Python con thừa kế nó sẵn.
`-E` chỉ thêm việc mang **toàn bộ** environment của người vận hành vào root — có thể gồm
credential AWS/SSO và biến nhạy cảm không liên quan — mà không được lợi gì.

```bash
sudo scripts/isolated-readiness-smoke.sh \
  --isolated-bucket <BUCKET_CÔ_LẬP> \
  --isolated-prefix <PREFIX_CÔ_LẬP> \
  --runtime-env-file <ĐƯỜNG_DẪN_ENV_RUNTIME> \
  --image-ref <IMAGE> \
  --production-bucket <BUCKET_PRODUCTION> \
  --production-prefix <PREFIX_PRODUCTION> \
  --receipt-dir docs/ops/evidence \
  --confirm-isolated-store
```

`--production-bucket` và `--production-prefix` là **bắt buộc**, truyền vào chính là **để công
cụ từ chối** khi đích trùng chúng. Nếu để tùy chọn thì bỏ qua được, mà bỏ qua đúng là điều
người đang vội sẽ làm — và khi đó phép so sánh duy nhất chặn bucket production sẽ không chạy.
Thiếu `--confirm-isolated-store` thì cũng không có gì được chạy.

Container tạm: `--detach`, bind `127.0.0.1:18000`, `ARTIFACT_BUCKET` / `ARTIFACT_PREFIX` /
`ARTIFACT_CACHE_DIR` override tường minh trên dòng lệnh (nên thắng env file), **không mount
volume nào**. `ARTIFACT_ENDPOINT_URL` cũng bị override về rỗng để vô hiệu hóa endpoint có thể
có trong env file; `Settings` chuẩn hóa giá trị rỗng thành `None`, tức là **dùng AWS S3** —
nếu chuỗi rỗng đi thẳng tới boto3 thì client không dựng được và mọi route trả `500` thay vì
`409`. API/Dashboard production, Caddy, pipeline timer, Compose volume và `.env.api`
production đều không bị đụng.

API key đi vào container qua `--env-file`, **không** qua tham số dòng lệnh — tham số thì `ps`
đọc được. Script không in key, không dump env, không in body response.

## Chờ container khởi động

`docker run --detach` trả về **trước khi** uvicorn bind cổng, nên request đầu tiên có thể bị
từ chối một cách bình thường. Công cụ poll `/health` cho tới khi nhận `200`, mặc định tối đa
`--ready-timeout-seconds 60`, mỗi `--ready-poll-seconds 1`. Quá hạn thì báo fail có giới hạn
thay vì treo, và thông báo chỉ nói "no answer yet" hoặc "status N" — không nêu host, cổng hay
tên thư viện client.

## Dọn container tạm

Tự động, hai lớp độc lập: module Python xóa container trong `finally`, và script bọc ngoài
`trap cleanup EXIT INT TERM` cho trường hợp interpreter bị kill. Cả hai đều chạy khi assertion
fail.

Nếu vẫn còn sót:

Tên container là **duy nhất theo từng lần chạy**
(`customer-intelligence-isolated-readiness-smoke-<timestamp>-<pid>`) và **không cho override**.
Tên cố định là nguy hiểm: nếu `docker run` fail vì trùng tên, `trap` sẽ xóa mất container của
người khác — container mà lần chạy này không hề tạo ra.

Nếu vẫn còn sót, tìm rồi xóa đúng cái của mình:

```bash
sudo docker ps -a --filter name=customer-intelligence-isolated-readiness-smoke- --format '{{.Names}}	{{.CreatedAt}}'
sudo docker rm --force <TÊN_CONTAINER>
```

## Tiêu chí PASS

Tất cả các điều sau phải đúng:

- `/health` → `200`.
- `/v1/customer/1/summary`, `/v1/customer/1/recommendation`, `/v1/customer/1/insight` → **`409`**.
- Cả ba có `error.code == "DATA_NOT_READY"`.

**Không** chấp nhận `500`, `401`, `404` hay `200` là pass. `409` kèm `SCORE_NOT_READY` cũng
không pass — đó là mã của Sprint 2, không phải contract v1.

## Receipt

Chỉ được ghi khi **toàn bộ** assertion pass. Nội dung: status, error code, request ID, image
ref, timestamp. **Không** có tên bucket, prefix, endpoint, API key hay body response.

**Không ghi đè.** Nếu `--receipt-dir` đã có receipt, lệnh **từ chối** thay vì thay thế: hai lần
chạy khác image, khác thời điểm, và bản cũ có thể đã được ai đó trích dẫn. Mỗi lần chạy dùng
một thư mục mới.

Receipt tự khai nó **không phải** cái gì: không phải Team C evidence, không phải source-read
evidence, không chứng minh snapshot nào đó đúng hay phục vụ được. Nó chỉ là một status
readiness, quan sát một lần, trên một store cố ý để rỗng.

## Trạng thái hiện tại

**Chưa chạy lần nào trên AWS thật.** Phần code và test đã xong và chạy hoàn toàn offline
(`tests/ops/test_isolated_readiness_smoke.py`, không Docker, không AWS, không network).

Tài liệu này **không** ghi "đã pass" cho tới khi có receipt từ một lần chạy thật. Hành vi
tương ứng ở tầng offline đã được khóa trong
`tests/unit/test_artifact_store.py::test_the_sprint2_customer_routes_answer_not_ready_within_their_contract`,
nhưng test bằng fake client không thay thế được việc quan sát `NoSuchKey` thật, IAM thật và
image thật.
