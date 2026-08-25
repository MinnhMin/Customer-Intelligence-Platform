# Customer Intelligence Platform v1.0

Nền tảng biến dữ liệu khách hàng thô của Team A thành các câu trả lời mà Marketing, CRM và
AI Agent dùng được ngay: khách này thuộc nhóm nào, điểm bao nhiêu, nên gợi ý gì, **và vì
sao**. Mọi gợi ý đều kèm quy tắc đã áp dụng cùng bằng chứng, không phải hộp đen.

README này là **cổng vào**. Nó đủ để một người ngoài Team B cài đặt, chạy được luồng demo
và biết đọc tiếp tài liệu nào. Chi tiết schema, công thức và từng rule nằm trong các tài
liệu được liên kết ở [mục 11](#11-danh-mục-tài-liệu).

## 1. Kiến trúc

```text
Team A Enterprise Data Platform
  GET /customers   GET /hotels   GET /bookings   GET /transactions
         │
         ▼  (ingestion theo lô, có snapshot và kiểm tra chất lượng)
Sprint 1 - Customer Profile + Customer Feature Dataset
         │
         ▼
Sprint 2 - Customer Score Dataset (RFM) + Segment
         │
         ▼
Sprint 3 - Recommendation Dataset (rule-based, có evidence)
         │
    ┌────┴──────────────────┐
    ▼                       ▼
Customer Intelligence   Dashboard
API v1                  (Streamlit)
    │
    ▼
Team C - AI Concierge
```

Sprint 1 là bước duy nhất gọi Team A: nó đọc bốn endpoint trên, lưu snapshot thô rồi
publish artifact. **Từ Sprint 2 trở đi, mỗi bước đọc artifact đã publish của bước trước**,
không tính lại bước trước, và ghi ra artifact mới kèm `run_id` trỏ ngược về nguồn. Nhờ vậy
mọi con số đều truy được về đúng lần chạy đã sinh ra nó.

**Điểm quan trọng nhất về ranh giới hệ thống:** API v1 và Dashboard **không gọi Team A**
khi phục vụ người dùng. Cả hai chỉ đọc file artifact đã publish trên đĩa. Team A chỉ được
gọi ở bước ingestion Sprint 1, chạy theo lô bằng CLI. Hệ quả thực tế: API và Dashboard
không bị ảnh hưởng khi Team A chậm hoặc lỗi, nhưng cũng **không tự có dữ liệu mới** cho
tới khi có người chạy lại pipeline.

## 2. Thành phần bàn giao v1.0

| Thành phần | Là gì | Tài liệu |
|---|---|---|
| **Customer Intelligence API v1** | Ba endpoint đọc cho consumer: `summary`, `insight`, `recommendation` | [API Guide v1](docs/sprint3/minh/customer_intelligence_api_usage_v1.md) |
| **Swagger / OpenAPI v1** | Contract chuẩn, phục vụ tại `/v1/docs` và `/v1/openapi.json` | [openapi.yaml](team-c-api-contract/openapi.yaml) |
| **Dashboard** | Ba màn hình Streamlit đọc artifact đã publish | [Dashboard Guide](docs/sprint3/minh/customer_intelligence_dashboard_v1_usage.md) |
| **Recommendation ruleset** | Bộ quy tắc YAML, đổi được mà không sửa source code | [Rule Document](docs/sprint3/vuong020304/recommendation_rule_document_v1.md) |
| **Recommendation Dataset** | Artifact sinh bởi pipeline Sprint 3, có `rule_version` và evidence | [Rule Document](docs/sprint3/vuong020304/recommendation_rule_document_v1.md) |
| **Tài liệu tích hợp Team C** | Cách gọi API từ AI Concierge | [Team C Integration Guide](docs/sprint3/vuong020304/team_c_integration_guide_v1.md) |
| **Business Definition** | Nghĩa nghiệp vụ của từng trường trong response | [Business Definition](docs/sprint3/vuong020304/business_definition_v1.md) |

## 3. Yêu cầu và cài đặt

Cần **Python 3.11 trở lên** (khai báo tại [pyproject.toml](pyproject.toml)).

```powershell
python -m pip install -e ".[dev]"
```

Extra `dev` cài cả runtime API (FastAPI, Uvicorn) lẫn Dashboard (Streamlit, Altair) nên
chạy được toàn bộ demo. Nếu chỉ cần một phần:

```powershell
python -m pip install -e ".[api]"
python -m pip install -e ".[dashboard]"
```

Tạo file cấu hình từ mẫu:

```powershell
Copy-Item .env.example .env
```

**Không commit `.env`.** Không commit token, API key, raw payload của Team A hay bất kỳ
artifact nào chứa dữ liệu khách hàng thật. `.env` cùng các thư mục artifact dưới `data/`
đã nằm trong [.gitignore](.gitignore); đừng dùng `git add -f` để vượt qua.

## 4. Cấu hình

Toàn bộ biến đọc qua [config.py](src/customer_intelligence/config.py). Bảng dưới chỉ nêu
những biến cần cho v1.0:

| Biến | Ý nghĩa |
|---|---|
| `TEAM_A_BASE_URL` | Base URL API Team A, **chỉ gồm scheme và host**, không chứa version, path, query hay credential — giá trị khác làm lệnh dừng ngay trước khi gọi Team A. **Chỉ dùng cho ingestion Sprint 1**, không dùng khi phục vụ API/Dashboard |
| `TEAM_A_API_PREFIX` | Route prefix ghép trước `/customers`, `/bookings`, `/hotels`, `/transactions`. Team A live hiện phục vụ dưới `/api/v1`, nên **phải đặt `TEAM_A_API_PREFIX=/api/v1`**. Mặc định trong code vẫn là chuỗi rỗng, không đặt thì mọi request rơi vào `404`. Chỉ nhận hai giá trị: rỗng hoặc `/api/v1`; giá trị khác làm lệnh dừng ngay trước khi gọi Team A |
| `TEAM_A_API_KEY` | Team A đã bật authentication, nên **bắt buộc cho mọi lần chạy `live`**: có giá trị thì mỗi request mang header `X-API-Key`, để trống thì không gửi header nào và Team A trả `401`. Vẫn tùy chọn với mode `fixture`/`backtest` |
| `CUSTOMER_INTELLIGENCE_API_KEY` | Khóa inbound cho Team C gọi API Team B. **Bắt buộc khi phục vụ mọi data route**; để trống hoặc thiếu thì API fail-closed bằng `503 API_AUTH_NOT_CONFIGURED` |
| `API_PUBLIC_PREFIX` | Prefix reverse proxy mà Swagger Sprint 2 dùng trong `servers`: rỗng khi Uvicorn chạy trực tiếp; đặt `/api` trong EC2 `.env.api` vì Caddy strip prefix trước khi proxy vào API |
| `TEAM_A_TIMEOUT_SECONDS` | Timeout mỗi request tới Team A (mặc định `10`) |
| `SPRINT1_SOURCE_MODE` | Sprint 1 đọc dữ liệu từ đâu: `live`, `fixture` hoặc `backtest`. Mặc định `live` |
| `RAW_SNAPSHOT_DIR` | Nơi lưu snapshot thô của mỗi lần ingest (mặc định `data/raw`) |
| `OUTPUT_DIR` | Nơi ghi dataset đã publish (mặc định `data/output`) |
| `REPORT_DIR` | Nơi ghi report của mỗi lần chạy (mặc định `data/reports`) |
| `SOURCE_RUN_ID` | `run_id` snapshot Sprint 1 mà API dùng để tra hồ sơ và feature |
| `SCORE_DATASET_RUN_ID` | `run_id` Customer Score Dataset Sprint 2. **Bắt buộc** cho Dashboard — thiếu nó Dashboard không mở được màn hình nào |
| `RECOMMENDATION_DATASET_RUN_ID` | `run_id` Recommendation Dataset Sprint 3. Bắt buộc cho cả ba route `/v1`. Với Dashboard, đây là biến cần để **hiển thị dữ liệu gợi ý** trên màn hình **Kết quả gợi ý** và trong **Chi tiết khách hàng**; thiếu nó cả hai màn hình vẫn mở được và báo trạng thái `NOT_READY`, các màn hình Sprint 2 chạy bình thường |
| `CANONICAL_CONTRACT_PATH` | Đường dẫn tới OpenAPI chuẩn mà `/v1/openapi.json` phục vụ. **Tùy chọn** — bỏ trống thì hệ thống tự tìm trong cây repo, đủ dùng cho bản cài local |

**Base URL và route prefix tách riêng.** Base URL live của Team A là
`https://edp-main-lz6pa4z6iq-as.a.run.app` — **chỉ scheme và host**. Bốn endpoint hiện
nằm dưới `/api/v1`, nên một lần chạy Sprint 1 `live` phải đặt
`TEAM_A_API_PREFIX=/api/v1`; để rỗng thì mọi request rơi vào `404`. Slash được chuẩn hóa
một chỗ, nên `/api/v1`, `api/v1/` và `/api/v1/` cho ra cùng một URL, và base URL có hay
không có slash cuối đều đúng. Ngược lại, **đừng** viết version vào `TEAM_A_BASE_URL`:
version nằm cả ở hai biến sẽ tạo ra đường dẫn lặp như `/api/v1/api/v1/customers`.

**Team A đã bật authentication.** Một lần chạy `live` cần `TEAM_A_API_KEY` có giá trị:
client gửi header `X-API-Key` ở mọi request tới Team A. Để trống thì không header nào được
gửi và Team A từ chối bằng `401`. Mode `fixture` và `backtest` không gọi Team A nên không
cần key.

**Team C -> Team B cũng có boundary riêng.** Mọi data route Sprint 2 và `/v1` yêu cầu
header `X-API-Key` mang giá trị của `CUSTOMER_INTELLIGENCE_API_KEY`. `/health`, `/docs`,
`/openapi.json`, `/v1/docs`, `/v1/openapi.json` và `/docs/oauth2-redirect` vẫn public.
`TEAM_A_API_KEY` là credential outbound riêng cho Team B -> Team A; không dùng nó cho
inbound API của Team B.

Swagger Sprint 2 dùng `API_PUBLIC_PREFIX` làm `servers` URL. Local Uvicorn để trống
để Try it out gọi trực tiếp `/customers`; production EC2 đặt `API_PUBLIC_PREFIX=/api`
để Try it out gọi `/api/customers`, là route Caddy chuyển vào API container.

Tạo key local hoặc production mà không ghi nó vào repository:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Thiếu hoặc sai inbound key lần lượt trả `503 API_AUTH_NOT_CONFIGURED` hoặc
`401 API_KEY_INVALID`; API không phân biệt missing và wrong client key.

Key là **secret**: không commit nó, không dán vào issue hay tài liệu, và không đưa vào
log, report, manifest hay bất kỳ bằng chứng nào. `.env.example` chỉ chứa tên biến với
giá trị rỗng. Trong mã nguồn, key được giữ dưới dạng `SecretStr` nên khi in `Settings`
hoặc `model_dump()` sẽ ra chỗ giữ chỗ chứ không ra giá trị thật.

**Mỗi lần chạy Sprint 1 đọc toàn bộ bốn nguồn Team A.** Không có chế độ chỉ đọc phần
thay đổi, và không có biến cấu hình nào để bật nó. `updated_at` là metadata của từng bản
ghi, không phải mốc để giới hạn phạm vi đọc — chi tiết và lý do nằm trong
[Team A Contract và Data Dictionary](docs/sprint1/vuong020304/team_a_contract_data_dictionary.md).

**Nguồn Team A hiện là hybrid, và client tự thích ứng theo từng response.** Chính response
quyết định cách đọc, không phải một biến cấu hình:

| Endpoint | Contract hiện tại | Client làm gì |
|---|---|---|
| `/customers`, `/bookings`, `/hotels` | Response có khối `pagination {page, page_size, total}` | Lặp cho tới khi số row thô nhận được bằng `pagination.total` |
| `/transactions` | Contract hiện tại không có query pagination, response không có khối `pagination` | Đọc một response dữ liệu đầy đủ |

Không cần cấu hình gì để chuyển giữa hai dạng, và không phải đặt trước endpoint nào thuộc
dạng nào: nếu Team A thêm `pagination` cho `/transactions`, client chuyển sang lặp mà không
cần sửa code hay biến môi trường.

**Số row của mỗi lần chạy là dữ liệu của lần chạy đó, không phải hằng số.** Tài liệu này
không ghim con số nào làm giá trị kỳ vọng; số row thực tế nằm trong `ingestion_counts` của
manifest và trong receipt của lần chạy tương ứng. Đã có một lần đọc nguồn live được ghi
nhận:
[receipt 20260824T041940Z-9f58f1ce](docs/sprint1/evidence/20260824T041940Z-9f58f1ce/team_a_source_read.json).

Client bắt được các lỗi phân trang mà nó thấy được từ response, nhưng **không** tự bảo
đảm được rằng nhiều trang cùng thuộc một thời điểm — điều đó phụ thuộc cam kết của phía
Team A. Xem phần giới hạn trong
[Team A Contract và Data Dictionary](docs/sprint1/vuong020304/team_a_contract_data_dictionary.md).

**`SPRINT1_SOURCE_MODE` và ngày chốt ảnh chụp.** `as_of_date` là **ngày chốt ảnh chụp
dữ liệu** — mốc mà mọi metric được tính tới — chứ không phải ngày chạy lệnh. Hỏi nguồn
live một ngày chốt ở **tương lai** sẽ cho ra một ảnh chụp trông đầy đủ nhưng thiếu mọi
booking và thanh toán còn chưa xảy ra, nên Sprint 1 từ chối chạy.

| Mode | Dùng khi nào | Ngày tương lai |
|---|---|---|
| `live` | Đọc API Team A thật | **Bị chặn** |
| `fixture` | Dữ liệu tất định trong repo | Cho phép |
| `backtest` | Dựng lại lịch sử | Cho phép |

Mốc ngày tính theo múi giờ **`Asia/Ho_Chi_Minh`**, không theo giờ máy chạy lệnh và
không theo UTC. Ngày **bằng hôm nay** là hợp lệ. Mặc định là `live` vì đó là mode chặt
nhất: quên khai báo thì bị kiểm tra chặt hơn chứ không lỏng hơn. Đặt sai tên mode sẽ
báo lỗi ngay khi đọc cấu hình, không âm thầm quay về một mode nào khác.

Đừng nhầm kiểm tra này với mốc cắt transaction khi tính doanh thu: kiểm tra ở đây chỉ
quyết định **có được bắt đầu lần chạy hay không**, không đụng tới cách tính bất kỳ
metric nào.

Ba biến `run_id` **không có giá trị mặc định** và cố ý để trống trong `.env.example`: mỗi
lần chạy pipeline sinh ra một `run_id` mới, nên chúng chỉ có nghĩa sau khi anh đã chạy
pipeline hoặc sinh fixture.

`.env` là nơi phù hợp để đặt secret runtime; điều tuyệt đối không được làm là **commit
hoặc ghi log** chúng. `.env.example` thì ngược lại — nó được commit, nên chỉ chứa giá trị
mẫu, không bao giờ chứa secret thật.

**Hành vi khi thiếu artifact:** cả ba route `/v1` trả **`409 DATA_NOT_READY`** cho một
khách hàng hợp lệ nếu **bất kỳ** run ID nào trong ba biến trên chưa được cấu hình, hoặc
được cấu hình nhưng trỏ tới một run chưa publish. Cùng mã lỗi đó còn xuất hiện khi cấu hình
đã đúng nhưng **riêng khách đó** không có dòng trong Score Dataset hoặc Recommendation
Dataset của run đang phục vụ.

Cả hai đều là trạng thái đúng, không phải lỗi hệ thống — chúng nói rằng chưa đủ dữ liệu đã
publish để trả lời. Đọc `error.message` để biết mình đang gặp trường hợp nào; mục 8 nêu
cách xử lý cho từng loại.

## 5. Chạy demo local

Bản cài mới **chưa có artifact nào**, nên clone xong chưa gọi API được ngay. Cần sinh dữ
liệu trước. Cách nhanh và an toàn nhất là dùng fixture đối soát: dữ liệu **giả lập, sinh
hoàn toàn bằng code, không chứa PII và không phải dữ liệu production**.

### 5.1. Sinh fixture

```powershell
python -m customer_intelligence.reconciliation.fixture --workspace-dir data/reconciliation_fixture
```

Lệnh in ra `SOURCE_RUN_ID` và `SCORE_DATASET_RUN_ID` — ghi lại hai giá trị này. Fixture tạo
100 khách trải đủ sáu segment, đi qua đúng pipeline thật của Sprint 1 và Sprint 2.

Thư mục `data/reconciliation_fixture/` đã được gitignore.

**Chạy lại lần sau:** lệnh trên từ chối ghi đè một workspace đã có, và báo
`reconciliation_fixture_manifest.json already exists`. Có hai cách xử lý: trỏ
`--workspace-dir` sang thư mục mới, hoặc thêm `--clean`. Lưu ý `--clean` **xóa toàn bộ
workspace cũ** trước khi sinh lại, nên mọi `run_id` đang cấu hình trong `.env` sẽ không còn
tồn tại và phải cập nhật lại theo giá trị mới.

Nếu muốn dùng dữ liệu Team A thật thay cho fixture, chạy pipeline Sprint 1 và Sprint 2
bằng CLI — xem
[Dashboard Guide](docs/sprint3/minh/customer_intelligence_dashboard_v1_usage.md) và
[API Guide v1](docs/sprint3/minh/customer_intelligence_api_usage_v1.md).

### 5.2. Sinh Recommendation Dataset

Trỏ `OUTPUT_DIR` và `REPORT_DIR` vào workspace fixture, rồi chạy pipeline Sprint 3:

```powershell
$env:OUTPUT_DIR = "data/reconciliation_fixture/output"
$env:REPORT_DIR = "data/reconciliation_fixture/reports"
python -m customer_intelligence.cli run-sprint3-recommendations --source-run-id "<SOURCE_RUN_ID>" --score-dataset-run-id "<SCORE_DATASET_RUN_ID>" --rules-path docs/sprint3/vuong020304/recommendation_rules_v1.yaml
```

Kết quả in ra một dict, trong đó `run_id` chính là `RECOMMENDATION_DATASET_RUN_ID`.

### 5.3. Điền cấu hình

Đặt vào `.env` (hoặc biến môi trường) bốn giá trị vừa có:

```dotenv
OUTPUT_DIR=data/reconciliation_fixture/output
REPORT_DIR=data/reconciliation_fixture/reports
SOURCE_RUN_ID=<SOURCE_RUN_ID>
SCORE_DATASET_RUN_ID=<SCORE_DATASET_RUN_ID>
RECOMMENDATION_DATASET_RUN_ID=<run_id từ bước 5.2>
CUSTOMER_INTELLIGENCE_API_KEY=<giá trị private của API runtime>
```

### 5.4. Chạy API

```powershell
uvicorn customer_intelligence.api.app:app --host 127.0.0.1 --port 8000
```

Lệnh này **chiếm terminal** cho tới khi anh dừng bằng `Ctrl+C`. Các bước 5.5 và 5.6 bên
dưới cần một **PowerShell terminal thứ hai**, mở tại cùng thư mục repo.

Mở Swagger:

| Đường dẫn | Là gì |
|---|---|
| `http://127.0.0.1:8000/v1/docs` | **Swagger v1** — contract bàn giao cho Team C |
| `http://127.0.0.1:8000/docs` | Swagger **Customer Insight API Sprint 2**, không phải v1 |

Hai trang này là hai contract khác nhau, cùng chạy trên một tiến trình. Consumer của v1
phải dùng `/v1/docs`.

### 5.5. Smoke test

Dùng `curl.exe` chứ không phải `curl`: trong PowerShell, `curl` là alias của
`Invoke-WebRequest` và nhận tham số khác hẳn.

```powershell
curl.exe -i "http://127.0.0.1:8000/health"
curl.exe -i -H "X-API-Key: $env:CUSTOMER_INTELLIGENCE_API_KEY" "http://127.0.0.1:8000/v1/customer/1/summary"
```

Health/docs phải trả `200`; data call không có key trả `401`. Trên fixture, khách `1` thuộc
segment VIP và nhận gợi ý `LUXURY_PACKAGE`. Mọi response v1 đều có `meta` kèm `request_id`,
`as_of_date`, `data_version` và `rule_version`.

### 5.6. Chạy Dashboard

Chạy trong terminal thứ hai (Uvicorn vẫn đang giữ terminal đầu):

```powershell
streamlit run src/customer_intelligence/dashboard/app.py
```

Mặc định Dashboard phục vụ tại `http://127.0.0.1:8501`. Streamlit in ra dòng `Local URL`
khi khởi động — nếu cổng 8501 đã bận thì đọc đúng URL trong terminal thay vì giả định 8501.

Dashboard đọc artifact trực tiếp từ đĩa nên **không cần** API đang chạy; hai thứ này độc
lập với nhau.

Dashboard dùng chung `.env`. Ba màn hình: Tổng quan, Kết quả gợi ý, Chi tiết khách hàng.
Cách đọc từng màn hình nằm trong
[Dashboard Guide](docs/sprint3/minh/customer_intelligence_dashboard_v1_usage.md).

## 6. Bộ quy tắc gợi ý

Rule là **cấu hình, không phải code**. Muốn đổi mapping segment sang gợi ý, sửa file YAML
rồi chạy lại pipeline Sprint 3 — không cần sửa, build hay deploy lại source.

Ruleset đang dùng: [recommendation_rules_v1.yaml](docs/sprint3/vuong020304/recommendation_rules_v1.yaml).

Mỗi lần chạy ghi lại `rule_version` và `ruleset_checksum` của đúng bộ quy tắc đã sinh ra
nó, nên luôn trả lời được câu "kết quả này ra từ bộ quy tắc nào".

Quy trình đổi rule đúng cách — gồm yêu cầu tăng version, chạy lại pipeline và đối chiếu
kết quả — nằm ở:

- [Rule Document](docs/sprint3/vuong020304/recommendation_rule_document_v1.md) — schema, operator, precedence, fallback, reload và rollback;
- [Business Definition](docs/sprint3/vuong020304/business_definition_v1.md) — nghĩa nghiệp vụ của persona, recommendation code, evidence và explanation;
- [Dashboard Guide, mục 11](docs/sprint3/minh/customer_intelligence_dashboard_v1_usage.md) — runbook đổi ruleset và kiểm chứng trên Dashboard.

README này **không** hướng dẫn sửa ruleset production. Làm theo các tài liệu trên.

## 7. Production CI/CD

Production dùng GitHub Actions, GHCR, AWS OIDC/SSM và một bucket S3-compatible riêng tư.
API và Dashboard không đọc `data/` được commit: chúng đọc pointer
`<ARTIFACT_PREFIX>/published/current.json`, tải đúng artifact theo ba `run_id` vào cache
cục bộ, rồi dùng các repository hiện có. Pipeline chỉ cập nhật pointer sau khi toàn bộ
Sprint 1 -> Sprint 3, reconciliation và validation hoàn thành; run cũ vẫn được phục vụ
nếu job thất bại.

Ba run đã chạy và đã kiểm chứng thì không cần chạy lại pipeline để đưa lên bucket. Lệnh
`customer-intelligence publish-existing-artifacts` publish đúng ba run ID có sẵn dưới
`OUTPUT_DIR`/`REPORT_DIR`: không gọi Team A, không tính lại metric, và đi qua đúng cùng một
`S3ArtifactStore.publish()` với cùng whitelist sáu object. Chạy `--dry-run` trước để kiểm tra
cục bộ mà không chạm tới AWS. Cú pháp, điều kiện hạ tầng bắt buộc trước lần publish thật, và
chính sách dữ liệu kèm theo: [AWS artifact store](docs/ops/aws-artifact-store.md).

Luồng Git:

```text
vuong020304 -> dev   (merge như hiện tại, CI chạy)
dev -> main          (Pull Request, check CI bắt buộc pass)
main                 (release workflow test, publish GHCR rồi deploy qua SSM)
```

Hai workflow là `.github/workflows/ci.yml` và `.github/workflows/release.yml`. Bật branch
protection cho `main`: yêu cầu Pull Request và check `CI / test`; không cho direct push.
Release chỉ chạy sau test, đẩy image bất biến theo commit SHA và tag `main`, sau đó gọi
SSM `AWS-RunShellScript`; SSH port `22` vẫn đóng.

GitHub Environment `production` cần các biến:

- `AWS_REGION=us-east-1`;
- `EC2_INSTANCE_ID=i-08e9a870e2574926d`;
- `AWS_ROLE_TO_ASSUME=arn:aws:iam::816344831543:role/customer-intelligence-github-deploy`.

Role chỉ được gọi `AWS-RunShellScript` trên instance trên. Trust policy và inline policy
được lưu trong `docs/ops/`; tạo OIDC provider `token.actions.githubusercontent.com` với
client ID `sts.amazonaws.com`, rồi dùng IAM Policy Simulator để kiểm tra role không gọi
được S3, IAM, EC2 termination hoặc SSM trên instance khác.

GHCR package phải được chuyển sang public thủ công trong GitHub Package settings ngay sau
lần publish thành công đầu tiên, trước khi EC2 pull image mà không cần registry credential.
Không ghi `CUSTOMER_INTELLIGENCE_API_KEY`, `TEAM_A_API_KEY`, DuckDNS token hay bất kỳ file `.env.*` nào vào Git, image hoặc
log Actions.

### 7.1. Bootstrap EC2 qua Session Manager

Chạy một lần trên EC2 bằng Session Manager. Các lệnh này không xóa file ignored runtime:

```bash
sudo mkdir -p /opt/customer-intelligence
cd /opt/customer-intelligence
sudo git init
sudo git remote remove origin 2>/dev/null || true
sudo git remote add origin git@github.com:vuong020304/Customer-Intelligence.git
sudo git fetch origin main
sudo git checkout -B main --force origin/main
sudo chmod 755 /opt/customer-intelligence/scripts/deploy-production.sh
```

Không chạy `git clean`: `.env.api`, `.env.dashboard`, `.env.pipeline` và
`.env.deployment` phải tồn tại ngoài Git. Nếu bật đồng bộ DuckDNS, credential của nó
cũng phải nằm ngoài Git.

Container Caddy cũ được chuyển sang Compose một lần, chỉ đụng đúng container đã tạo thủ công:

```bash
sudo docker stop customer-intelligence-caddy 2>/dev/null || true
sudo docker rm customer-intelligence-caddy 2>/dev/null || true
sudo docker compose --file /opt/customer-intelligence/docker-compose.production.yml up --detach caddy
```

Deploy thủ công trước khi bật Actions:

```bash
printf 'IMAGE_REF=ghcr.io/vuong020304/customer-intelligence:<40-char-commit-sha>\n' \
  | sudo tee /opt/customer-intelligence/.env.deployment >/dev/null
sudo chmod 600 /opt/customer-intelligence/.env.deployment
sudo /opt/customer-intelligence/scripts/deploy-production.sh
```

Kiểm tra sau deploy:

```bash
sudo docker compose --file /opt/customer-intelligence/docker-compose.production.yml ps
curl -fsS https://customer-intelligence.duckdns.org/api/health
curl -fsS https://customer-intelligence.duckdns.org/v1/docs
curl -fsS https://customer-intelligence.duckdns.org/v1/customer/1/summary
curl -fsS -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" https://customer-intelligence.duckdns.org/v1/customer/1/summary
curl -fsS -H "X-API-Key: $CUSTOMER_INTELLIGENCE_API_KEY" https://customer-intelligence.duckdns.org/api/customer/1/score
curl -fsS https://customer-intelligence.duckdns.org/
curl -fsS https://customer-intelligence.duckdns.org/api/docs
curl -fsS https://customer-intelligence.duckdns.org/api/openapi.json
```

## 8. Docker

`Dockerfile` đóng gói API, Dashboard và Pipeline trong một image Python 3.11. Image luôn
copy `team-c-api-contract/openapi.yaml`, nên API phải đặt
`CANONICAL_CONTRACT_PATH=/app/team-c-api-contract/openapi.yaml` như file Compose đã làm.

Trên host có Docker, tạo ba file ignored từ `.env.example`: `.env.api`, `.env.dashboard`
và `.env.pipeline`. `.env.api` phải chứa `CUSTOMER_INTELLIGENCE_API_KEY`,
`API_PUBLIC_PREFIX=/api` và credential S3 read-only; giữ file ở mode `600`.
`.env.dashboard` không nhận inbound API key. `.env.pipeline`
chỉ có `TEAM_A_API_KEY` và credential S3 được phép ghi; pipeline tự tạo key tạm cho
reconciliation in-process và không cần inbound API key. Sau đó chạy API và Dashboard:

Compose chỉ bind API và Dashboard trên `127.0.0.1`, không public trực tiếp ra Internet.
Nếu cần truy cập từ bên ngoài EC2, đặt reverse proxy/TLS phía trước và giới hạn nguồn
truy cập bằng Security Group.

```bash
docker build --tag customer-intelligence:local .
IMAGE_REF=customer-intelligence:local docker compose -f docker-compose.production.yml up -d api dashboard caddy

wait_for_health() {
  local url="$1"
  for attempt in $(seq 1 30); do
    if curl -fsS "$url"; then
      return 0
    fi
    sleep 2
  done
  echo "Health check failed: $url" >&2
  return 1
}

wait_for_health http://localhost:8000/health
wait_for_health http://localhost:8501/_stcore/health
```

Pipeline không chạy liên tục. Sau khi kiểm tra secret, chạy một lần bằng:

```bash
docker compose -f docker-compose.production.yml --profile pipeline run --rm pipeline
```

Trên EC2, systemd gọi đúng lệnh trên theo lịch `19:00 UTC` mỗi ngày. Cài unit qua Session
Manager:

```bash
sudo install -o root -g root -m 644 deploy/systemd/customer-intelligence-pipeline.service /etc/systemd/system/
sudo install -o root -g root -m 644 deploy/systemd/customer-intelligence-pipeline.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now customer-intelligence-pipeline.timer
sudo systemctl list-timers customer-intelligence-pipeline.timer
sudo systemctl start customer-intelligence-pipeline.service
sudo journalctl -u customer-intelligence-pipeline.service --no-pager
```

Một lần chạy thành công phải tạo pointer mới ở `customer-intelligence/published/current.json`;
kiểm tra thêm dữ liệu `/segments` sau khi cache API được làm mới. Chỉ Pipeline nhận
`TEAM_A_API_KEY` và credential S3 ghi artifact; API nhận `CUSTOMER_INTELLIGENCE_API_KEY`
cùng credential S3 đọc, còn Dashboard chỉ dùng credential đọc.

### 8.1. Đồng bộ DuckDNS (tùy chọn)

DuckDNS không cần cho API, Dashboard hoặc pipeline. Chỉ thực hiện mục này nếu EC2 không
có Elastic IP và cần tự động đồng bộ DNS sau khi public IPv4 thay đổi; nếu đã có Elastic IP,
bỏ qua toàn bộ mục này.

Tạo credential file root-only trên EC2, không đặt token trong GitHub hay repository:

```bash
sudo install -d -o root -g root -m 700 /etc/customer-intelligence
sudoedit /etc/customer-intelligence/duckdns.env
sudo chmod 600 /etc/customer-intelligence/duckdns.env
```

File chỉ có hai biến `DUCKDNS_TOKEN` và `DUCKDNS_DOMAIN=customer-intelligence`. Cài timer:

```bash
sudo install -o root -g root -m 644 deploy/systemd/customer-intelligence-duckdns.service /etc/systemd/system/
sudo install -o root -g root -m 644 deploy/systemd/customer-intelligence-duckdns.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now customer-intelligence-duckdns.timer
sudo systemctl start customer-intelligence-duckdns.service
sudo systemctl status customer-intelligence-duckdns.service --no-pager
```

Nếu đã cài, timer chạy sau boot hai phút và lặp mỗi năm phút. Chỉ restart EC2 trong maintenance window;
sau đó kiểm tra `getent ahostsv4 customer-intelligence.duckdns.org` trỏ tới public IPv4 mới
và hai endpoint HTTPS ở trên vẫn healthy.

Không commit `.env`, artifact, Docker registry credential, AWS credential hoặc DuckDNS token.

## 9. Xử lý lỗi thường gặp

| Hiện tượng | Nghĩa | Cách xử lý |
|---|---|---|
| `400 INVALID_CUSTOMER_ID` | `{id}` trên URL không phải số nguyên dương | Sửa lại request. `/v1/customer/abc/summary` là ví dụ sai |
| `401 API_KEY_INVALID` | Header `X-API-Key` thiếu hoặc không khớp | Nạp key inbound đúng vào `CUSTOMER_INTELLIGENCE_API_KEY`; không retry |
| `404 CUSTOMER_NOT_FOUND` | Không có khách này trong snapshot đang phục vụ, hoặc khách đã bị quarantine | Kiểm tra `customer_id` có trong snapshot không; đây không phải lỗi hệ thống |
| `409 DATA_NOT_READY` — **do cấu hình hoặc run** | `error.message` nêu tên một biến hoặc một `run_id`, ví dụ `SOURCE_RUN_ID is not configured` hay `Source run '...' has not been published yet`. **Bất kỳ** biến nào trong ba biến `SOURCE_RUN_ID`, `SCORE_DATASET_RUN_ID`, `RECOMMENDATION_DATASET_RUN_ID` đang trống hoặc trỏ tới run chưa publish đều gây lỗi này | Kiểm đúng biến mà message nêu trong `.env`, và kiểm artifact của run đó có trên đĩa dưới `OUTPUT_DIR`/`REPORT_DIR` không. Thiếu thì làm lại mục 5.1 đến 5.3 |
| `409 DATA_NOT_READY` — **do riêng khách hàng đó** | `error.message` là `Customer has no published score row...` hoặc `Customer has no published recommendation row...`. Cấu hình **không** sai: run đang phục vụ hợp lệ, nhưng khách này bị loại khỏi đúng run đó | **Đừng sửa `.env`** — sẽ không giải quyết được gì. Mở report của run để xem vì sao khách bị loại. **Thiếu recommendation row:** mảng `quarantined` (có `customer_id`, `issue_types`, `reasons`) trong `REPORT_DIR/sprint3/<RECOMMENDATION_DATASET_RUN_ID>/recommendation_dataset_result.json`. **Thiếu score row:** kiểm theo hai bước — (1) mở `REPORT_DIR/sprint2/<SCORE_DATASET_RUN_ID>/score_dataset_result.json` và tìm khách trong mảng `quarantined` (có `customer_id`, `issue_types`); (2) nếu không thấy, lấy `prevalidation_run_id` ghi sẵn trong chính file đó rồi mở `REPORT_DIR/sprint2/<prevalidation_run_id>/prevalidation_result.json` và tìm trong mảng `excluded`. Muốn đưa khách vào lại thì phải xử lý nguyên nhân dữ liệu rồi publish run mới |
| `500 CANONICAL_CONTRACT_UNAVAILABLE` tại `/v1/openapi.json` | Không tìm thấy file OpenAPI chuẩn | Kiểm tra [team-c-api-contract/openapi.yaml](team-c-api-contract/openapi.yaml) còn trong repo; nếu chạy ngoài repo thì đặt `CANONICAL_CONTRACT_PATH` trỏ tới file đó |
| `503 API_AUTH_NOT_CONFIGURED` | Runtime chưa có `CUSTOMER_INTELLIGENCE_API_KEY` | Cấu hình secret trên đúng API service, kiểm tra file `.env.api` mode `600`, rồi restart; không retry |
| Dashboard báo Recommendation `NOT_READY` | Chưa cấu hình run ID, hoặc artifact chưa publish | Các màn hình Sprint 2 vẫn chạy bình thường. Cấu hình `RECOMMENDATION_DATASET_RUN_ID` rồi bấm "Làm mới dữ liệu đã publish" |
| Dashboard báo Recommendation `CORRUPT` | Artifact tồn tại nhưng nội dung, checksum hoặc lineage không nhất quán | **Không** sửa file thủ công. Publish lại run mới |
| Swagger không có ba route v1 | Đang mở `/docs` (Sprint 2) thay vì `/v1/docs` | Mở `/v1/docs`. Xem lại mục 5.4 |

Mỗi response của ba data endpoint `/v1/customer/{id}/...` mang một `request_id` trong
`meta`. Hai route tài liệu `/v1/docs` và `/v1/openapi.json` không dùng envelope này nên
không có `request_id`. Khi báo lỗi, gửi `request_id` cùng các `run_id` đang cấu hình.

## 10. Bảo mật và dữ liệu

- Không commit `.env`, token, API key hay credential dưới mọi hình thức. `CUSTOMER_INTELLIGENCE_API_KEY` chỉ dùng cho Team C -> Team B; `TEAM_A_API_KEY` chỉ dùng cho Team B -> Team A.
- Không commit raw payload của Team A, dataset chứa dữ liệu khách hàng thật hay ảnh chụp
  màn hình có PII.
- Response `/v1` chỉ mang `customer_id` và `display_name` cho phần định danh; Dashboard
  cũng vậy. Không thêm email, số điện thoại hay ngày sinh vào bất kỳ đầu ra nào.
- Khi cần đối chiếu lỗi giữa các team, dùng `request_id` và `run_id` thay vì gửi kèm dữ
  liệu khách hàng.
- Fixture ở mục 5 là dữ liệu giả lập. Đừng dùng bất kỳ con số nào từ đó làm kết luận
  kinh doanh.

## 11. Danh mục tài liệu

**Sprint 3 - bàn giao v1.0**

- [Customer Intelligence API v1 Usage Guide](docs/sprint3/minh/customer_intelligence_api_usage_v1.md) — endpoint, request/response, error code, smoke test.
- [OpenAPI v1 (canonical)](team-c-api-contract/openapi.yaml) — contract chuẩn; [README của contract](team-c-api-contract/README.md).
- [Team C Integration Guide v1.0](docs/sprint3/vuong020304/team_c_integration_guide_v1.md) — hướng dẫn tích hợp cho AI Concierge.
- [Recommendation Rule Document v1.0](docs/sprint3/vuong020304/recommendation_rule_document_v1.md) — schema rule, precedence, fallback, reload/rollback.
- [Business Definition v1.0](docs/sprint3/vuong020304/business_definition_v1.md) — nghĩa nghiệp vụ của từng trường trong response.
- [Dashboard v1.0 Usage Guide](docs/sprint3/minh/customer_intelligence_dashboard_v1_usage.md) — ba màn hình, bằng chứng áp dụng quy tắc, runbook đổi ruleset.

**Sprint 2 - score, segment và insight**

- [Dashboard Guide Sprint 2](docs/sprint2/minh/dashboard_guide.md) — bốn khu vực phân tích trên màn hình Tổng quan.
- [Score Formula](docs/sprint2/minh/score_formula.md) — công thức RFM và ý nghĩa `customer_score`.
- [Segmentation Rule Definition](docs/sprint2/vuong020304/segmentation_rule_definition.md) — quy tắc của sáu segment.
- [Customer Insight API Spec Sprint 2](docs/sprint2/minh/customer_insight_api_spec.md) — contract của các route không có tiền tố `/v1`.

**Sprint 1 - nền tảng dữ liệu**

- [Feature Dataset Contract](docs/sprint1/minh/feature_dataset_contract.md) — định nghĩa từng trường của Customer Feature Dataset.
- [Business Definition Sprint 1](docs/sprint1/minh/business_definition.md) — Valid Booking, Revenue và Favorite Hotel.
- [Customer 360 Model](docs/sprint1/vuong020304/customer_360_model.md) — mô hình hợp nhất khách hàng.
- [Team A Contract và Data Dictionary](docs/sprint1/vuong020304/team_a_contract_data_dictionary.md) — bốn endpoint nguồn và quan hệ dữ liệu.
- [Data Quality Report](docs/sprint1/toan/data_quality_report.md) — cách ghi nhận vấn đề chất lượng dữ liệu.

## 12. Kiểm thử

Toàn bộ test tự động chạy offline: không có test nào gọi API thật của Team A hay Team C.
Các suite là những cách chọn khác nhau trên cùng một bộ test.

| Lệnh | Chạy cái gì | Khi nào |
|---|---|---|
| `pytest -m smoke -q` | Một test đại diện cho mỗi chặng Sprint 1 → Sprint 2 → Sprint 3 → API → Dashboard, cộng một lần chạy liên tục qua cả năm chặng | Mỗi commit, và trước khi demo |
| `pytest -m core_dq -q` | Metric, RFM, segment, rule gợi ý, nullability, quarantine, checksum, lineage | Khi sửa business hoặc data logic |
| `pytest -m integration_api -q` | Pipeline trên fixture, repository, API `TestClient`, wiring Dashboard, contract/OpenAPI | Trước khi mở PR hoặc merge |
| `pytest -q` | Regression: toàn bộ test offline | Trước release hoặc commit quan trọng |

```powershell
pytest -m smoke -q
```

```powershell
pytest -m core_dq -q
```

```powershell
pytest -m integration_api -q
```

```powershell
pytest -q
```

**Regression không có marker riêng.** `pytest -q` là tập toàn bộ; một test không mang
marker nào vẫn luôn chạy trong đó. Đừng cộng ba suite kia lại để suy ra độ phủ.

`pytest -m smoke` là smoke tự động trên fixture; mục 5.5 là smoke thủ công bằng `curl.exe`
trên API đang chạy. Kiểm chứng với dữ liệu Team A thật nằm ngoài pytest và phải được chạy
theo quy trình integration/evidence riêng.

### 12.1. Quality gate trên CI

Workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) chạy đúng bộ test offline ở
trên, không thêm bộ nào khác.

**Kích hoạt:** `pull_request` vào `dev` hoặc `main`, và `push` lên `dev` hoặc `main`.

**Các gate, theo thứ tự chạy:**

| Gate | Lệnh | Bắt lỗi gì |
|---|---|---|
| Whitespace | `git diff --check <base của event> HEAD` | Trailing whitespace, blank line ở EOF, conflict marker trong toàn bộ range được đẩy lên. Base lấy theo event: PR dùng tip của base branch, push dùng commit trước lần push — nên push nhiều commit vẫn được kiểm cả loạt, không chỉ commit cuối |
| Collection | `python -m pytest --collect-only -q` | Lỗi import, lỗi cú pháp, marker chưa khai báo — trước khi chạy test nào |
| Smoke | `python -m pytest -m smoke -q` | Một chặng trong Sprint 1 → Dashboard bị gãy |
| Core DQ | `python -m pytest -m core_dq -q` | Metric, RFM, segment, rule, quarantine, checksum, lineage |
| Integration/API | `python -m pytest -m integration_api -q` | Pipeline trên fixture, repository, API, Dashboard wiring, contract/OpenAPI |
| Regression | `python -m pytest -q` | Toàn bộ, gồm cả test không mang marker |

Mỗi gate là một step riêng nên log của Actions chỉ rõ gate nào đỏ.

**Môi trường:** Ubuntu runner, cài `pip install -e ".[dev]"`. Phiên bản Python lấy từ
`.python-version` (hiện là `3.13.5`) qua `python-version-file`, không viết lại số trong
workflow: `pyproject.toml` chỉ khai sàn `requires-python = ">=3.11"`, còn bản được pin cho
repo nằm ở `.python-version`, nên CI đi theo đúng pin đó và tự chuyển khi pin đổi. Chạy ma
trận nhiều phiên bản là một quyết định riêng.

Một lần CI đỏ **cần được điều tra**, không kết luận trước nguyên nhân: có thể là hồi quy thật,
cũng có thể là khác biệt Linux hoặc phiên bản Python so với máy đang phát triển.

**Nằm ngoài workflow này:** live probe và source-read receipt với dữ liệu Team A thật, build
và chạy Docker image, deploy Render, cùng mọi thứ cần Prism/Postman/Newman. Chúng cần daemon,
network hoặc credential, nên vẫn chạy theo quy trình integration/evidence riêng. CI không đọc
`.env` và không dùng secret nào.

**Còn phải làm trên GitHub sau khi workflow được merge:** bật branch protection cho `dev` và
`main` rồi đặt job `Offline quality gates` thành required check. Repo không tự bật được từ
file workflow.
