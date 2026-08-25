# AWS artifact store

Tài liệu này dành cho người ngoài nhóm. Nó trả lời ba câu: **cái gì được đưa lên S3, cái gì
tuyệt đối không, và điều gì xảy ra khi bucket chưa sẵn sàng.**

## Store này để làm gì

API và Dashboard chạy trên máy khác với máy chạy pipeline, nên chúng cần đọc được artifact
mà pipeline đã publish.

**Bucket không chỉ chứa một bộ artifact.** Object đặt tên theo run ID và là immutable, nên
artifact của các lần publish trước vẫn nằm đó. Thứ chọn ra **một** bộ đang phục vụ là object
pointer `published/current.json`: runtime đọc pointer, rồi chỉ đọc đúng sáu object mà pointer
khai. Dọn artifact cũ là việc của lifecycle policy ở tầng hạ tầng, không phải của ứng dụng.

Đây **không** phải bản sao lưu của `data/`, không phải data lake, không phải nơi chứa dữ liệu
thô.

## Whitelist: đúng sáu object

| Object | Ai đọc |
|---|---|
| `output/<source_run_id>/customer_dataset.json` | Dashboard (hồ sơ khách), API |
| `output/<source_run_id>/customer_feature_dataset.json` | API, Dashboard |
| `output/sprint2/<score_dataset_run_id>/customer_score_dataset.json` | API, Dashboard |
| `output/sprint3/<recommendation_dataset_run_id>/customer_recommendation_dataset.json` | API v1 |
| `reports/sprint2/<score_dataset_run_id>/score_dataset_result.json` | Checksum + lineage của Score Dataset |
| `reports/sprint3/<recommendation_dataset_run_id>/recommendation_dataset_result.json` | Checksum + lineage của Recommendation Dataset |

Danh sách sinh ra **từ ba run ID**, không phải từ việc quét thư mục. Publisher không bao giờ
duyệt cây `data/`, nên một file lạ rơi vào workspace cũng không có đường lên bucket.

**Không bao giờ được publish**, và không có cờ nào bật lên được:

- `data/raw/` — payload thô của Team A;
- `data_quality_report.json` — `issue_summary.examples` nhúng nguyên giá trị thô;
- `.env`, API key, token, `Authorization`, header hay query string;
- artifact trung gian của Sprint 2 (pre-validation, scoring, segmentation).

### Kiểm bằng schema allowlist, không phải danh sách cấm

Mỗi artifact có một **danh sách field được phép**, khai trong
`storage/artifact_store.py`. Field không nằm trong danh sách thì:

- với **ba** dataset (Feature, Score, Recommendation): publish **dừng**, không upload gì;
- với Customer Profile: artifact được **chiếu xuống allowlist** — field ngoài danh sách (ví
  dụ `email`) bị loại khỏi bản publish, publish không dừng. Xem mục dưới;
- với hai report: field bị **loại khỏi bản publish**.

Hai cách xử lý khác nhau là có chủ ý. Ba dataset kia chỉ chứa số liệu đã tính, nên một field
lạ xuất hiện là dấu hiệu upstream đổi mà chưa ai review — dừng lại là đúng. Customer Profile
thì **luôn** chứa field không được publish (đó là bản chất của nó), nên dừng ở đó sẽ khiến
publish không bao giờ chạy được.

Vì sao không dùng danh sách cấm: danh sách cấm chỉ chặn được những tên field mà ai đó nghĩ
ra trước. `contact_email`, `raw_payload`, `authorization_header`, hay một secret nằm dưới key
chung như `value` đều lọt qua nó. Allowlist thì mặc định từ chối, nên thêm field mới vào
artifact là một thay đổi **phải sửa schema** — nhìn thấy được trong diff.

Kiểm áp dụng cho cả cấu trúc lồng: `evidence` và từng `matched_conditions` có schema riêng.

Hai report được publish dưới dạng **projection**: chúng còn chứa `quarantined` — danh sách
khách bị loại kèm lý do — mà runtime không đọc từ bản trong bucket. Bản publish chỉ giữ
những field mà runtime và kiểm lineage thật sự dùng.

## Customer Profile: đã thu gọn, phần còn lại cần một quyết định

`customer_dataset.json` trên đĩa chứa `name`, `email`, `phone`, `birthday`, `gender`,
`nationality`. Bản **được publish** không phải bản đó — store chiếu nó xuống đúng các field
mà runtime đọc:

| Field | Publish? | Ai đọc |
|---|---|---|
| `customer_id` | Có | Mọi consumer |
| `name` | Có | `/v1` chiếu thành `display_name`; Dashboard hiển thị `display_name` |
| `gender`, `nationality`, `created_at`, `updated_at` | Có | Route `/profile` của Sprint 2 |
| `email`, `phone`, `birthday` | **Không** | Không route nào đọc |

Ba định danh liên lạc bị loại **tại ranh giới**, không phải "để trong bucket rồi không ai
đọc". Artifact cục bộ giữ nguyên; chỉ thứ rời khỏi máy mới bị thu gọn. Năm artifact còn lại
định danh khách bằng `customer_id` và không gì khác.

**Phần còn lại vẫn là dữ liệu cá nhân.** `name` không phải dữ liệu ẩn danh, và tài liệu này
không tuyên bố ngược lại. Publish nó vẫn là một lần chuyển dữ liệu cá nhân ra khỏi máy, nên
trước khi bật publisher thật cần **chốt tường minh** bốn điểm:

| Cần chốt | Nội dung |
|---|---|
| Data classification | Xếp loại bộ artifact này, và ai là owner |
| Mã hóa | SSE bật ở bucket (SSE-S3 hoặc SSE-KMS); nếu KMS thì key policy tách riêng |
| IAM tách vai | Runtime **chỉ đọc**; publisher không đọc được ngoài prefix của mình; không role nào có quyền xóa |
| Retention | Giữ artifact của run cũ bao lâu, lifecycle rule nào xóa, ai duyệt |

Nếu câu trả lời là "không chấp nhận `name` rời máy" thì bước tiếp theo là giả danh: publish
`display_name` đã hash hoặc bỏ hẳn, Dashboard hiển thị theo `customer_id`. Đó là **thay đổi
hành vi Dashboard** nên cần quyết định riêng — hạng mục này không tự làm.

## Publish an toàn

1. Đọc đúng sáu file theo whitelist; resolve từng path, chặn traversal và symlink.
2. Parse và kiểm chính sách dữ liệu cho **cả sáu** file.
3. Kiểm lineage và checksum: hai report phải khai đúng ba run ID, đúng `dataset_path`, và
   `dataset_checksum` phải khớp dataset thật.
4. Chỉ khi tất cả qua hết mới gửi request S3 đầu tiên. Một file trượt = **không upload gì**.
5. Mỗi object ghi bằng **conditional write `If-None-Match: *`** — S3 chỉ nhận khi key chưa
   tồn tại. Đọc trước rồi ghi sau là không đủ: hai publisher có thể cùng thấy "chưa có" rồi
   cùng ghi. S3 trả `412 PreconditionFailed` (hoặc `409 ConditionalRequestConflict` khi hai
   lệnh ghi đua nhau); cả hai được xử lý như nhau: đọc lại object, **byte giống hệt** thì coi
   như retry an toàn, **byte khác** thì dừng vì hai run đang tranh cùng một run ID.
6. Pointer ghi **cuối cùng**, bằng conditional update trên ETag (`If-Match`); lần publish đầu
   dùng `If-None-Match: *`. Publisher thua cuộc nhận lỗi rõ ràng và **không ghi đè** — không
   có overwrite mù.

Vì pointer viết sau cùng, reader hoặc thấy trọn bộ mới, hoặc vẫn thấy bộ cũ. Không bao giờ
thấy snapshot dở.

## Pointer

```json
{"schema_version": 2, "runs": {...ba run ID...}, "artifact_digests": {"<đường dẫn>": "<sha256>"}}
```

Schema **strict**: thiếu field, thừa field, hoặc sai version đều bị từ chối. Pointer do
backend cũ ghi (chỉ có ba run ID, không digest) là **unsafe** vì không kiểm chứng được — store
từ chối phục vụ nó và yêu cầu publish lại bằng backend hiện tại. Không có suy đoán, không có
tương thích im lặng.

## Đọc phía runtime

- **Không gọi `ListBucket`.** Chỉ đọc pointer và đúng sáu key mà pointer khai.
- Kiểm digest từng object sau khi tải, rồi kiểm lineage qua hai report.
- Cache cục bộ được tái dùng **chỉ khi** từng file khớp digest trong pointer; file bị sửa hay
  cắt cụt coi như không có cache.
- Lỗi tách bạch: **không có bucket**, **không có pointer**, pointer trỏ tới object **đã mất**,
  access denied, checksum sai, lineage sai. Ba loại đầu ở tầng S3 đều là `404`, nhưng ý nghĩa
  khác hẳn nhau — xem mục dưới.
- Thông báo lỗi chỉ nêu **đường dẫn artifact tương đối** — không bucket, không prefix, không
  lỗi gốc của AWS, không header.

## Khi store chưa sẵn sàng — và khi store hỏng

Hai chuyện khác nhau, và **không được gộp**: "chưa publish lần nào" là trạng thái bình
thường, còn "bị từ chối quyền / checksum sai / lineage lệch" là dấu hiệu có gì đó sai. Gộp
cả hai thành `DATA_NOT_READY` sẽ giấu mất lỗi IAM, tampering hay corruption dưới một status
trông như chờ đợi bình thường.

**Chỉ việc thiếu pointer — trong một bucket có thật — mới là "chưa sẵn sàng".** Hai trường
hợp `404` còn lại đều là lỗi:

- **Không có bucket** (`NoSuchBucket`): sai tên bucket, sai endpoint, hoặc bucket bị xóa.
  Không có chỗ nào để publisher ghi vào, nên chờ không giải quyết được gì.
- **Pointer khai object mà bucket không có**: snapshot hỏng — publish dở dang, lifecycle rule
  xóa quá tay, hoặc trỏ sai prefix.

| Trạng thái | `/health` | `/v1/customer/{id}/*` | Sprint 2 `/customer/{id}/*` | Sprint 2 `/customers`, `/segments` |
|---|---|---|---|---|
| Chưa publish lần nào (bucket có, không có pointer) | `200` | `409 DATA_NOT_READY` | `409 SCORE_NOT_READY` | `500` (xem ghi chú) |
| Không có bucket / sai endpoint | `200` | `500 INTERNAL_ERROR` | `500 INTERNAL_ERROR` | `500` |
| Pointer khai object mà bucket không có | `200` | `500 INTERNAL_ERROR` | `500 INTERNAL_ERROR` | `500` |
| Access denied, checksum sai, lineage lệch, lỗi provider | `200` | `500 INTERNAL_ERROR` | `500 INTERNAL_ERROR` | `500` |

Process **luôn khởi động được** trong cả hai: `/health` là liveness probe, không phụ thuộc
S3. Dashboard degrade theo luồng chưa-sẵn-sàng sẵn có, không crash.

**Ghi chú về hai route danh sách.** Spec S2-ANL-02 cố định status set của `/customers` và
`/segments` là `200`/`500`, nên chúng vẫn trả `500` khi chưa có snapshot. Đổi sang `409` là
**thay đổi public contract** và cần quyết định riêng. Route theo customer thì spec đã có
`409 SCORE_NOT_READY`, nên chúng dùng đúng mã đó.

Phân biệt quan trọng: `409` chỉ dành cho trường hợp **remote store chưa publish**. Một
`SOURCE_RUN_ID` cấu hình sai ở local vẫn trả `500` — đó là lỗi cấu hình, và trả "thử lại sau"
sẽ che mất nó.

## Hai chế độ

| | Local (mặc định) | S3 |
|---|---|---|
| Bật bằng | Không cấu hình gì | Đặt `ARTIFACT_BUCKET` |
| Đọc từ | `data/output`, `data/reports` trên đĩa | Bucket, tải về cache rồi đọc |
| Run ID | Ba biến `*_RUN_ID` | Lấy từ pointer trong bucket |
| Dùng khi | Phát triển, fixture, backtest, test | Runtime tách khỏi máy chạy pipeline |

Không đặt `ARTIFACT_BUCKET` thì không gì thay đổi. Cấu hình chỉ gồm giá trị không nhạy cảm:
bucket, prefix, endpoint. **Không có access key trong code, config hay file ví dụ** — runtime
dùng credential sẵn có của instance.

## Hạ tầng: chưa làm gì

Tài liệu này mô tả **code**. Chưa tạo bucket, chưa sửa bucket policy, chưa upload object,
chưa chạy pipeline.

### Immutability phải được cưỡng chế ở bucket, không chỉ ở code

Hiện tại tính immutable do **code** bảo đảm: store luôn gửi `If-None-Match: *`. Một publisher
có `s3:PutObject` mà quên header đó — hoặc một công cụ khác dùng cùng role — vẫn ghi đè được.
Trước khi bật publisher thật, bucket policy phải biến điều kiện đó thành ràng buộc hạ tầng.

S3 hỗ trợ đúng việc này bằng condition key `s3:if-none-match` và `s3:if-match`
([AWS: Enforce conditional writes on Amazon S3 buckets](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes-enforce.html)).

**`Allow` kèm `Condition` là không đủ.** Một statement `Allow` chỉ *không áp dụng* khi
condition không khớp — nó không cấm. Nếu role publisher còn một `Allow s3:PutObject` ở
identity policy khác (hoặc ở permission set, hoặc từ một công cụ khác dùng chung role), thì
request thiếu header vẫn được cho phép: hai `Allow` hợp nhau, không trừ nhau. Chỉ `Deny` tường
minh mới thắng mọi `Allow`. AWS cũng minh họa đúng như vậy ở Example 2 của trang trên
(`BlockNonConditionalObjectCreation`).

Khung policy cho layout này — thay `ACCOUNT_ID`, `BUCKET`, `PREFIX` và tên role bằng giá trị
thật lúc tạo, **không** commit giá trị thật vào repo:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "PublisherMayOnlyCreateArtifacts",
      "Effect": "Allow",
      "Principal": {"AWS": "arn:aws:iam::ACCOUNT_ID:role/PUBLISHER_ROLE"},
      "Action": "s3:PutObject",
      "Resource": [
        "arn:aws:s3:::BUCKET/PREFIX/output/*",
        "arn:aws:s3:::BUCKET/PREFIX/reports/*"
      ],
      "Condition": {"Null": {"s3:if-none-match": "false"}}
    },
    {
      "Sid": "PublisherMaySwapThePointerOnly",
      "Effect": "Allow",
      "Principal": {"AWS": "arn:aws:iam::ACCOUNT_ID:role/PUBLISHER_ROLE"},
      "Action": "s3:PutObject",
      "Resource": "arn:aws:s3:::BUCKET/PREFIX/published/current.json",
      "Condition": {"Null": {"s3:if-match": "false"}}
    },
    {
      "Sid": "PublisherFirstPointerWrite",
      "Effect": "Allow",
      "Principal": {"AWS": "arn:aws:iam::ACCOUNT_ID:role/PUBLISHER_ROLE"},
      "Action": "s3:PutObject",
      "Resource": "arn:aws:s3:::BUCKET/PREFIX/published/current.json",
      "Condition": {"Null": {"s3:if-none-match": "false"}}
    },
    {
      "Sid": "PublisherMayReadForConditionalWrites",
      "Effect": "Allow",
      "Principal": {"AWS": "arn:aws:iam::ACCOUNT_ID:role/PUBLISHER_ROLE"},
      "Action": "s3:GetObject",
      "Resource": [
        "arn:aws:s3:::BUCKET/PREFIX/output/*",
        "arn:aws:s3:::BUCKET/PREFIX/reports/*",
        "arn:aws:s3:::BUCKET/PREFIX/published/current.json"
      ]
    },
    {
      "Sid": "RuntimeIsReadOnly",
      "Effect": "Allow",
      "Principal": {"AWS": "arn:aws:iam::ACCOUNT_ID:role/RUNTIME_ROLE"},
      "Action": "s3:GetObject",
      "Resource": [
        "arn:aws:s3:::BUCKET/PREFIX/output/*",
        "arn:aws:s3:::BUCKET/PREFIX/reports/*",
        "arn:aws:s3:::BUCKET/PREFIX/published/current.json"
      ]
    },
    {
      "Sid": "DenyArtifactWriteWithoutIfNoneMatch",
      "Effect": "Deny",
      "Principal": "*",
      "Action": "s3:PutObject",
      "Resource": [
        "arn:aws:s3:::BUCKET/PREFIX/output/*",
        "arn:aws:s3:::BUCKET/PREFIX/reports/*"
      ],
      "Condition": {
        "Null": {"s3:if-none-match": "true"},
        "Bool": {"s3:ObjectCreationOperation": "true"}
      }
    },
    {
      "Sid": "DenyPointerWriteWithoutPrecondition",
      "Effect": "Deny",
      "Principal": "*",
      "Action": "s3:PutObject",
      "Resource": "arn:aws:s3:::BUCKET/PREFIX/published/current.json",
      "Condition": {
        "Null": {"s3:if-none-match": "true", "s3:if-match": "true"},
        "Bool": {"s3:ObjectCreationOperation": "true"}
      }
    },
    {
      "Sid": "DenyWritesOutsideThePublishedLayout",
      "Effect": "Deny",
      "Principal": "*",
      "Action": "s3:PutObject",
      "NotResource": [
        "arn:aws:s3:::BUCKET/PREFIX/output/*",
        "arn:aws:s3:::BUCKET/PREFIX/reports/*",
        "arn:aws:s3:::BUCKET/PREFIX/published/current.json"
      ]
    },
    {
      "Sid": "NobodyDeletes",
      "Effect": "Deny",
      "Principal": "*",
      "Action": ["s3:DeleteObject", "s3:DeleteObjectVersion"],
      "Resource": "arn:aws:s3:::BUCKET/PREFIX/*"
    }
  ]
}
```

Ghi chú khi áp dụng:

- Ba statement `Deny` mới là thứ cưỡng chế, không phải các `Allow`. `DenyArtifactWriteWithoutIfNoneMatch`
  chặn mọi `PutObject` vào `output/` và `reports/` không mang `If-None-Match`, kể cả khi
  request đó được một identity policy khác cho phép. Đó là điểm khác biệt: `Allow` kèm
  condition chỉ im lặng khi không khớp, còn `Deny` thì thắng mọi `Allow`.
- `DenyPointerWriteWithoutPrecondition` dùng hai key trong cùng một `Null` block; IAM `AND`
  chúng lại, nên nó chỉ chặn khi **thiếu cả hai** header. Pointer vẫn ghi được bằng
  `If-Match` (swap) hoặc `If-None-Match` (lần đầu), và không ghi được bằng gì khác.
- `DenyWritesOutsideThePublishedLayout` là bản sao hạ tầng của whitelist trong code: dù ai đó
  chạy sai công cụ hay sai đường dẫn, `data/raw/` cũng không có key hợp lệ để ghi vào.
  **Lưu ý:** `NotResource` phủ toàn bộ bucket, nên statement này giả định bucket **dùng riêng**
  cho artifact store. Nếu bucket còn prefix khác đang được ghi, phải bỏ statement này hoặc
  tách bucket.
- `Bool: s3:ObjectCreationOperation` là bắt buộc theo tài liệu AWS: `CreateMultipartUpload`,
  `UploadPart`, `UploadPartCopy` không nhận header điều kiện, nên `Deny` phải miễn cho chúng.
  `CompleteMultipartUpload` — bước thực sự tạo object — vẫn nằm trong tầm `Deny`, nên không có
  đường vòng qua multipart. Store hiện chỉ gọi `PutObject` (artifact là JSON nhỏ).
- **Bật enforcement thì `CopyObject` vào prefix này sẽ hỏng**: AWS ghi rõ request không kèm
  `If-None-Match`/`If-Match` nhận `403`, còn request có kèm nhận `501 Not Implemented`. Không
  ảnh hưởng publisher hiện tại, nhưng cần biết trước khi ai đó định copy artifact bằng
  `aws s3 cp` giữa các bucket.
- Pointer là object **duy nhất** được phép ghi đè, và chỉ bằng `If-Match` (compare-and-swap).
- `s3:GetObject` cho publisher là **bắt buộc**, không phải tiện tay: AWS yêu cầu cả
  `s3:PutObject` lẫn `s3:GetObject` cho conditional write dùng `If-Match`, và store còn cần
  đọc lại object khi gặp `412` để phân biệt retry với xung đột run ID.
- Quyền đọc của **cả hai** role giới hạn ở `output/`, `reports/` và pointer, không phải
  `PREFIX/*`. Runtime chỉ đọc đúng sáu key mà pointer khai, nên `PREFIX/*` là rộng hơn mức
  cần: nếu sau này có object lạ nằm dưới prefix — `PREFIX/raw/...` chẳng hạn — thì không role
  nào của ứng dụng đọc được nó.
- Nếu bucket bật versioning, cân nhắc **S3 Object Lock** cho prefix artifact để immutability
  không phụ thuộc riêng bucket policy.
- Deny xóa phủ luôn cả publisher. Dọn artifact cũ làm bằng **lifecycle rule** ở tầng bucket,
  không phải bằng quyền cấp cho ứng dụng.
- Policy trên chưa được áp dụng ở đâu cả, và **chưa được kiểm chứng trên môi trường thật**:
  nó cần review của người có quyền IAM trước khi đưa vào dùng.

Bucket policy, lifecycle, versioning và mã hóa là **task hạ tầng riêng** sau khi code này
được review.
