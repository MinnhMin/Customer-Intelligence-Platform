# Công Việc Cá Nhân Theo Sprint

**Owner:** Nguyễn Khánh Toàn, Data Engineer

**Cập nhật:** 27/07/2026
**Tiến độ:** 0/14 task bắt buộc `DONE`. `S1-DATA-01` đã có sản phẩm bàn giao (manifest ghi `base_url`/`fetched_at`/`snapshot_checksums`, test chứng minh tái lập) và đang ở `REVIEW`, chờ PR merge vào `dev`; 12 task P0 còn lại ở `BACKLOG` do chờ phụ thuộc từ Customer 360 (Vương) hoặc Analytics (Minh); 2 task P2 ở `DEFERRED`.

## Trạng Thái

| Trạng thái | Ý nghĩa |
|---|---|
| `BACKLOG` | Chưa thể bắt đầu vì đầu vào hoặc phụ thuộc chưa sẵn sàng. |
| `TODO` | Phụ thuộc đã sẵn sàng, có thể bắt đầu. |
| `IN PROGRESS` | Đang thực hiện. |
| `BLOCKED` | Có blocker rõ ràng cần bên khác xử lý. |
| `REVIEW` | Sản phẩm bàn giao đã xong và đạt tiêu chí nghiệm thu, đang chờ người review nghiệm thu. |
| `DEFERRED` | Bonus; chỉ làm sau khi Sprint tương ứng đạt Definition of Done. |

Bộ trạng thái đầy đủ và Định nghĩa Hoàn thành nằm ở [README Backlog](BACKLOG/README.md).

## Sprint 1: Customer 360 Foundation — Kỹ thuật dữ liệu

**Mục tiêu của tôi:** Nạp dữ liệu Team A qua API một cách tái lập được, làm sạch/chuẩn hóa Customer, kiểm tra tính toàn vẹn tham chiếu, và sinh Customer Dataset + Customer Feature Dataset + Data Quality Report làm đầu vào cho Sprint 2.

### Task Bắt Buộc

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S1-DATA-01` | Quy trình nạp API Team A có thể tái lập, snapshot/manifest đầu vào thô | P0 | `S1-C360-01` (REVIEW) | `REVIEW` — bằng chứng: `tests/integration/test_sprint1_pipeline.py::test_sprint1_pipeline_is_reproducible_for_same_input` |
| `S1-DATA-02` | Customer Dataset sạch và các rule chuyển đổi (email/phone/null/trùng) | P0 | `S1-DATA-01`, `S1-C360-03` (Business Rule identity — chưa làm, chặn bởi Vương) | `BACKLOG` |
| `S1-DATA-03` | Kiểm tra booking thiếu và tính nhất quán tham chiếu | P0 | `S1-DATA-01`, `S1-DATA-02` | `BACKLOG` |
| `S1-DATA-04` | Sinh Customer Dataset và Customer Feature Dataset chính thức | P0 | `S1-C360-04`, `S1-ANL-02` (chưa làm, chặn bởi Minh), `S1-DATA-02`, `S1-DATA-03` | `BACKLOG` |
| `S1-DATA-05` | Phát hành Data Quality Report (thay thế bản `TEMPLATE_INCOMPLETE` hiện tại) | P0 | `S1-DATA-02`, `S1-DATA-03`, `S1-DATA-04` | `BACKLOG` |

### Bonus Đã Hoãn

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S1-DATA-06` | Fixture kiểm thử tổng hợp 10.000 customer, có seed | P2 | Sprint 1 DoD | `DEFERRED` |

## Sprint 2: Customer Segmentation & Insight Engine — Scoring Pipeline và Data Validation

**Mục tiêu của tôi:** Pre-validate dữ liệu đầu vào từ Sprint 1, xây scoring pipeline tái lập được, sinh Customer Score Dataset đã kiểm tra và phát hành Validation Report.

### Task Bắt Buộc

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S2-DATA-01` | Pre-validation dữ liệu và danh sách dòng đủ điều kiện xử lý | P0 | Feature Dataset/Business Metrics/DQ Report Sprint 1, `S2-C360-01` | `BACKLOG` |
| `S2-DATA-02` | Scoring pipeline có thể tái lập | P0 | `S2-DATA-01`, `S2-DOC-03` | `BACKLOG` |
| `S2-DATA-03` | Customer Score Dataset đã kiểm tra và tập dòng cách ly | P0 | `S2-C360-03`, `S2-DATA-02` | `BACKLOG` |
| `S2-DATA-04` | Sprint 2 Validation Report | P0 | `S2-DATA-01`, `S2-DATA-03`, `S2-ANL-04` | `BACKLOG` |

## Sprint 3: Recommendation & Customer Intelligence API — Recommendation Pipeline, Data Validation và Release

**Mục tiêu của tôi:** Triển khai Rule Loader/Processor đọc YAML/JSON, xây Recommendation Pipeline tái lập được, chứng minh reload rule không sửa source, và đóng gói toàn nền tảng bằng Docker.

### Task Bắt Buộc

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S3-DATA-01` | Rule Loader, validator và Rule Processor (YAML/JSON) | P0 | `S3-C360-02` | `BACKLOG` |
| `S3-DATA-02` | Recommendation Pipeline có thể tái lập và Recommendation Dataset | P0 | `S3-DATA-01` | `BACKLOG` |
| `S3-DATA-03` | Recommendation Validation Report và fixture kiểm thử | P0 | `S3-DATA-02` | `BACKLOG` |
| `S3-DATA-04` | Bằng chứng reload rule không sửa source, so sánh output trước/sau | P0 | `S3-DATA-02`, `S3-C360-03` | `BACKLOG` |
| `S3-DOC-05` | Docker packaging và hướng dẫn chạy toàn nền tảng | P0 | `S3-DATA-02`, `S3-ANL-02` | `BACKLOG` |

### Bonus Đã Hoãn

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S3-DATA-05` | Schema và pipeline mẫu cho Recommendation History | P2 | Sprint 3 DoD | `DEFERRED` |

## Thứ Tự Khởi Động

1. Bắt đầu ngay với `S1-DATA-01`: hoàn thiện `TeamAClient` (`src/customer_intelligence/clients/team_a.py`) thành quy trình nạp API tái lập được, có manifest/snapshot đầy đủ — đây là task duy nhất không còn phụ thuộc chặn.
2. Theo dõi `S1-C360-03` (Vương) và `S1-ANL-02` (Minh); ngay khi hai task này xong, chuyển tiếp `S1-DATA-02` → `S1-DATA-03` → `S1-DATA-04` → `S1-DATA-05`.
3. Không tự đặt rule identity hay công thức metric khi hai tài liệu nguồn trên chưa có — implement bám sát tài liệu được duyệt, không suy diễn.
4. Sprint 2 và Sprint 3 chỉ bắt đầu khi Sprint trước đạt Definition of Done tương ứng (xem [BACKLOG/README.md](BACKLOG/README.md)).

## Nguồn Chi Tiết

- [Product Backlog](BACKLOG/PRODUCT_BACKLOG.md)
- [Sprint 1 Backlog](BACKLOG/SPRINT_1_CUSTOMER_360_FOUNDATION.md)
- [Sprint 2 Backlog](BACKLOG/SPRINT_2_SEGMENTATION_INSIGHT.md)
- [Sprint 3 Backlog](BACKLOG/SPRINT_3_RECOMMENDATION_API.md)
- [Task Tracker](docs/Customer_Intelligence_Task_Tracker.xlsx)
