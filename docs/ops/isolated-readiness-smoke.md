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
4. Image API cần kiểm đã có sẵn trên host, và API container đang chạy (image lấy từ nó).
5. **Ops image đã build** trên host (xem mục dưới).
6. File env runtime có `CUSTOMER_INTELLIGENCE_API_KEY`, `ARTIFACT_BUCKET`, `ARTIFACT_PREFIX`.

Không có bước nào yêu cầu sửa policy production, và quy trình này không được phép sửa.

## Host EC2 chỉ có Docker

Host production **không có Python, pip hay dependency của app**, và sẽ không được cài. Bản
đầu của tool gọi `python -m ...` trên host nên dừng ngay với `sudo: python: command not
found` — đúng với kiến trúc, không phải lỗi môi trường.

Vì vậy phần orchestration chạy trong **ops runner container** ngắn hạn:

```text
host (scripts/isolated-readiness-smoke.sh)
  -> ops runner container   (--rm, có Docker CLI + orchestration)
       -> target API container  (bind 127.0.0.1:18000, runner tự xóa)
```

Ops image build từ **chính app image** (`Dockerfile.ops`) nên code bị kiểm và code đi kiểm
cùng một commit; nó cài **Docker CLI, và chỉ CLI** (`docker-cli`). **Không cài daemon, không
chạy daemon** — runner chỉ dùng client nói chuyện với Engine của host qua socket được mount.

Dockerfile có **assertion lúc build**: `command -v docker && docker --version`. Nếu một lần đổi
base image hay đổi tên package làm mất CLI, build **fail ngay tại chỗ** thay vì fail trên EC2
giữa chừng một lượt smoke đã kịp tạo container.

`docker-cli` là package riêng từ **Debian trixie** trở đi (bookworm trở về trước, CLI chỉ nằm
trong `docker.io`). Base của runner **chính là image API đang chạy**, và trên EC2 nền đó đã được
xác nhận là trixie — package cài ra báo `26.1.5+dfsg1-9+deb13u1`, `deb13` là trixie — nên
`docker-cli` khả dụng.

Nếu về sau base quay lại Debian cũ hơn, **người build runner không sửa được**: `BASE_IMAGE` là
image application đã deploy, đọc từ container đang chạy. Đường xử lý đúng là một PR riêng sửa
`Dockerfile` của application, build và release image application mới, rồi mới build runner trên
nền đó. Đừng thêm `docker.io` vào đây để vượt qua lỗi apt — đó chính là kéo daemon trở lại.

```bash
sudo docker build --build-arg BASE_IMAGE=<APP_IMAGE>   --file Dockerfile.ops --tag customer-intelligence-ops:local .
```

### Docker socket = quyền root trên host

Runner cần `/var/run/docker.sock` vì việc của nó là tạo và xóa target container. **Mount
socket vào một container tương đương trao quyền root trên host**: cái gì nói chuyện được với
Engine thì khởi động được container privileged.

Nên socket chỉ được mount **ở đúng wrapper opt-in này**, vào một container **sống đúng một
lượt smoke**, và **không bao giờ** vào API, Dashboard hay Pipeline — ba container thường trực
không có Docker CLI và không mount socket. `docker-compose.production.yml` không hề nhắc tới
`docker.sock`, và có test khóa điều đó.

`--network host` là bắt buộc trên Linux: target bind `127.0.0.1:18000` của **host**, runner
chạy bridge sẽ không với tới loopback đó.

### Mount và quyền

| Mount | Chế độ | Vì sao |
|---|---|---|
| `/var/run/docker.sock` | rw | Tạo/xóa target container. Xem cảnh báo trên |
| `.env.api` → `/run/smoke/env.api` | **ro** | API key và cấu hình production. Runner chỉ đọc |
| `<thư mục receipt host>` → `/run/smoke/receipt` | rw | **Mount dữ liệu ghi được duy nhất ngoài Docker socket**, đúng phạm vi receipt |

Không mount source repo, không mount `/opt/customer-intelligence`, không mount volume cache
hay workspace của Compose.

**Runner chạy bằng root trong container.** Trên EC2, runtime env file là root-only và Docker
socket là `root:docker` mode `660` — tiến trình không đặc quyền đọc được **cả hai đều không**.
Đây không phải nâng quyền: mount socket vốn đã trao quyền tương đương root trên host, chạy
tiến trình bằng root không thêm gì. Thứ thật sự kiểm soát rủi ro là socket chỉ được mount vào
runner ngắn hạn này.

**`--host-receipt-dir` được chuẩn hóa thành đường dẫn tuyệt đối.** Docker Engine 23 trở lên
**có** chấp nhận host path tương đối cho `--volume`, nên đây không phải sửa lỗi mà là làm cho
lệnh rõ ràng và audit được: cùng một chuỗi đó đi vào bind mount, vào `mkdir` exclusive, và vào
dòng script in ra — một đường dẫn mang nghĩa khác nhau tùy thư mục làm việc của người gọi là
thứ về sau không ai đối chiếu được. Wrapper tự thêm `$(pwd)/` nếu bạn đưa đường dẫn tương đối;
các bước trước trong runbook dùng đường dẫn tương đối theo repo nên thói quen đó dễ mang sang.

## Chạy

```bash
sudo scripts/isolated-readiness-smoke.sh   --isolated-bucket <BUCKET_CÔ_LẬP>   --isolated-prefix <PREFIX_CÔ_LẬP>   --host-receipt-dir <THƯ_MỤC_CHƯA_TỒN_TẠI>   --confirm-isolated-store
```

Chỉ ba thứ do người chạy quyết: bucket cô lập, prefix cô lập, và nơi đặt receipt. Wrapper
**từ chối** `--image-ref`, `--production-bucket`, `--production-prefix`, `--receipt-dir`,
`--runtime-env-file` nếu bị truyền vào, vì mỗi thứ đó đều **đọc từ deployment** chứ không phải
từ người gõ lệnh:

- **Image under test** lấy bằng `docker inspect` trên API container đang chạy.
- **Bucket/prefix production** đọc từ runtime env file. Trước đây chúng là cờ, mà cờ thì bỏ
  qua được — và bỏ qua đúng là điều người vội sẽ làm. Đọc từ env file nghĩa là so sánh với
  **cấu hình thật của deployment**, và không thể bỏ qua: env file không khai đủ thì lệnh dừng.
- **Đường dẫn nội bộ chứa API key** (`/run/smoke/env.api`) cố định trong wrapper.

Biến môi trường cho host khác chuẩn: `API_CONTAINER`, `OPS_IMAGE`, `RUNTIME_ENV_FILE`.

Thiếu `--confirm-isolated-store` thì không có gì chạy.

Target container: `--detach`, bind `127.0.0.1:18000`, override `ARTIFACT_BUCKET` /
`ARTIFACT_PREFIX` / `ARTIFACT_CACHE_DIR` / `ARTIFACT_ENDPOINT_URL` tường minh trên dòng lệnh
(nên thắng env file), **không mount volume nào**. API/Dashboard production, Caddy, pipeline
timer, Compose volume và `.env.api` production đều không bị đụng.

API key đi vào target qua `--env-file`, **không** qua tham số — tham số thì `ps` đọc được.
Script không in key, không dump env, không in body response.

## Chờ container khởi động

`docker run --detach` trả về **trước khi** uvicorn bind cổng, nên request đầu tiên có thể bị
từ chối một cách bình thường. Công cụ poll `/health` cho tới khi nhận `200`, mặc định tối đa
`--ready-timeout-seconds 60`, mỗi `--ready-poll-seconds 1`. Quá hạn thì báo fail có giới hạn
thay vì treo, và thông báo chỉ nói "no answer yet" hoặc "status N" — không nêu host, cổng hay
tên thư viện client.

## Dọn container tạm

Ba lớp độc lập, đều chạy khi assertion fail:

1. Runner container dùng `docker run --rm` — Engine tự xóa khi nó thoát.
2. Module Python xóa target container trong `finally`.
3. Wrapper `trap cleanup EXIT INT TERM` xóa **cả hai** (target và runner) cho trường hợp
   runner bị kill outright.

Tên của cả hai container là **duy nhất theo từng lần chạy** và **không cho override**. Tên cố
định là nguy hiểm: nếu `docker run` fail vì trùng tên, `trap` sẽ xóa container của người khác —
container mà lần chạy này không hề tạo ra.

Thư mục receipt trên host tạo bằng `mkdir` **không** `-p` (exclusive, atomic), và `trap` chỉ
`rmdir` khi nó **còn rỗng** — smoke fail thì không để lại thư mục rỗng làm lượt sau từ chối
oan, mà receipt đã ghi thì không bao giờ bị xóa.

Nếu vẫn còn sót, tìm rồi xóa đúng cái của mình:

```bash
sudo docker ps -a --filter name=customer-intelligence-isolated-readiness- --format '{{.Names}}	{{.CreatedAt}}'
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

Nói rõ để khỏi hiểu nhầm: **runner container được test offline không có nghĩa Gate 5 đã pass
trên production.** Test chỉ chứng minh wrapper dựng đúng lệnh, mount đúng phạm vi, và dọn đúng
thứ nó tạo ra. Việc `NoSuchKey` thật trên bucket cô lập có ra `409 DATA_NOT_READY` hay không
thì chỉ một lần chạy thật mới trả lời được.

Tài liệu này **không** ghi "đã pass" cho tới khi có receipt từ một lần chạy thật. Hành vi
tương ứng ở tầng offline đã được khóa trong
`tests/unit/test_artifact_store.py::test_the_sprint2_customer_routes_answer_not_ready_within_their_contract`,
nhưng test bằng fake client không thay thế được việc quan sát `NoSuchKey` thật, IAM thật và
image thật.
