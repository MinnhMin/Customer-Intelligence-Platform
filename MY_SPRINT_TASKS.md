# Công Việc Cá Nhân Theo Sprint

**Owner:** Cao Đặng Quốc Vương, Customer Intelligence Lead

**Cập nhật:** 29/07/2026
**Tiến độ:** 7/23 task bắt buộc hoàn thành. `S1-C360-01` đến `S1-C360-04`, `S1-DOC-01`, `S1-DOC-02` và `S1-INT-01` đã `DONE`; 16 task P0/P1 còn lại ở `BACKLOG`; 4 task P2 ở `DEFERRED`.

## Trạng Thái

| Trạng thái | Ý nghĩa |
|---|---|
| `BACKLOG` | Chưa thể bắt đầu vì đầu vào hoặc phụ thuộc chưa sẵn sàng. |
| `REVIEW` | Sản phẩm bàn giao đã xong và đạt tiêu chí nghiệm thu, đang chờ người review nghiệm thu. |
| `DEFERRED` | Bonus; chỉ làm sau khi Sprint tương ứng đạt Definition of Done. |

Bộ trạng thái đầy đủ và Định nghĩa Hoàn thành nằm ở [README Backlog](BACKLOG/README.md).

## Sprint 1: Customer 360 Foundation

**Mục tiêu:** Xây Customer Profile và Customer Feature Dataset tái lập được từ API Team A để làm đầu vào cho Sprint 2.

### Task Bắt Buộc

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S1-C360-01` | Phân tích API/Data Dictionary Team A, sơ đồ field và quan hệ | P0 | API contract; `GET /customers`; `GET /bookings`; Hotel API; Data Dictionary | `DONE` |
| `S1-C360-02` | Model Customer 360 và schema Customer Profile | P0 | `S1-C360-01` | `DONE` |
| `S1-C360-03` | Business Rule phân giải identity và dựng profile | P0 | `S1-C360-01`, `S1-C360-02` | `DONE` |
| `S1-C360-04` | Contract Customer Model và Feature Dataset đã review | P0 | `S1-C360-02`, `S1-ANL-02` | `DONE` |
| `S1-DOC-01` | Customer Dictionary và Business Definition | P0 | `S1-C360-03`, `S1-ANL-02`, `S1-DATA-04` | `DONE` |
| `S1-DOC-02` | README bàn giao Sprint 2 | P1 | `S1-DATA-05`, `S1-DOC-01` | `DONE` |
| `S1-INT-01` | Bằng chứng tích hợp đầu-cuối và tài liệu demo Sprint Review | P0 | `S1-DATA-04`, `S1-DATA-05`, `S1-DOC-01` | `DONE` |

### Bonus Đã Hoãn

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S1-DOC-03` | Tài liệu khái niệm và ánh xạ Semantic Layer | P2 | `S1-DOC-01`, Sprint 1 DoD | `DEFERRED` |

## Sprint 2: Customer Segmentation & Insight Engine

**Mục tiêu:** Tạo segmentation, score, Insight API và Dashboard đơn giản từ dữ liệu chuẩn hóa Sprint 1.

### Task Bắt Buộc

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S2-C360-01` | Segmentation Framework và ma trận precedence/fallback | P0 | Customer Profile, Feature Dataset, Business Metrics và Data Quality Report Sprint 1 | `BACKLOG` |
| `S2-C360-02` | Rule Definition cho sáu segment | P0 | `S2-C360-01` | `BACKLOG` |
| `S2-C360-03` | Logic segmentation rule-based đã review và bộ kiểm thử rule | P0 | `S2-C360-01`, `S2-C360-02`, `S2-DATA-01` | `BACKLOG` |
| `S2-C360-04` | Kịch bản kiểm tra và nhật ký kết quả segmentation | P0 | `S2-C360-03`, `S2-DATA-03` | `BACKLOG` |
| `S2-DOC-02` | Rule Definition segmentation đã review | P0 | `S2-C360-02`, `S2-C360-04` | `BACKLOG` |
| `S2-INT-01` | Bằng chứng tích hợp Feature Dataset -> Segment/Score -> Insight API/Dashboard và Team C gọi API | P0 | `S2-C360-04`, `S2-DATA-04`, `S2-ANL-04`, `S2-DOC-01`, `S2-DOC-02`, `S2-DOC-03` | `BACKLOG` |

### Bonus Đã Hoãn

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S2-C360-05` | Persona thử nghiệm và ánh xạ feature | P2 | Sprint 2 DoD | `DEFERRED` |
| `S2-C360-06` | Prototype Rule Engine đọc YAML/JSON | P2 | Sprint 2 DoD, `S2-DOC-02` | `DEFERRED` |

## Sprint 3: Recommendation & Customer Intelligence API

**Mục tiêu:** Phát hành Customer Intelligence Platform v1.0 với recommendation rule-based, API versioned và tích hợp Team C.

### Task Bắt Buộc

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S3-C360-01` | Recommendation Strategy v1.0 và ma trận persona-to-offer | P0 | Customer Profile, Feature Dataset, Segmentation và Customer Score Sprint 2 | `BACKLOG` |
| `S3-C360-02` | Schema rule YAML/JSON, file mẫu, precedence và fallback | P0 | `S3-C360-01`, `S2-DOC-02`, `S2-DOC-03` | `BACKLOG` |
| `S3-C360-03` | Kịch bản Recommendation Business Rule đã review | P0 | `S3-C360-02`, `S3-DATA-03` | `BACKLOG` |
| `S3-INT-01` | API contract v1.0 và biên bản thống nhất Team B - Team C | P0 | `S3-C360-01`, Customer Insight API contract Sprint 2 | `BACKLOG` |
| `S3-DOC-01` | Integration Guide cho Team C | P0 | `S3-INT-01`, `S3-ANL-03` | `BACKLOG` |
| `S3-DOC-02` | Rule Document v1.0 | P0 | `S3-C360-03`, `S3-DATA-04` | `BACKLOG` |
| `S3-DOC-03` | Business Definition v1.0 | P0 | `S3-C360-01`, `S3-ANL-01` | `BACKLOG` |
| `S3-INT-02` | Bằng chứng kiểm thử tích hợp Customer Intelligence API với Team C | P0 | `S3-ANL-02`, `S3-ANL-03`, `S3-INT-01`, `S3-DOC-01` | `BACKLOG` |
| `S3-DOC-07` | Product slides và Sprint Review | P1 | `S3-C360-03`, `S3-INT-02`, `S3-DOC-03` | `BACKLOG` |
| `S3-INT-03` | Release checklist và xác minh Customer Intelligence Platform v1.0 đầu-cuối | P0 | `S3-INT-02`, `S3-ANL-04`, `S3-DOC-01` đến `S3-DOC-07` | `BACKLOG` |

### Bonus Đã Hoãn

| ID | Công việc / bàn giao | Ưu tiên | Phụ thuộc | Trạng thái |
|---|---|---|---|---|
| `S3-C360-04` | Thiết kế thử nghiệm A/B Recommendation Strategy và fixture mô phỏng | P2 | Sprint 3 DoD | `DEFERRED` |

## Thứ Tự Khởi Động

1. Bắt đầu với `S1-C360-01`: thu thập và xác nhận toàn bộ API contract/Data Dictionary từ Team A.
2. Sau khi `S1-C360-01` xong, triển khai song song `S1-C360-02` và phần Analytics/Data Engineering phụ thuộc.
3. Chỉ chuyển sang Sprint 2 sau khi có Customer Profile, Customer Feature Dataset, Business Metrics, Data Quality Report và README bàn giao từ Sprint 1.
4. Chỉ chuyển sang Sprint 3 sau khi Segment, Customer Score Dataset, Insight API, Dashboard và Rule/Score Document Sprint 2 được bàn giao.

## Nguồn Chi Tiết

- [Product Backlog](BACKLOG/PRODUCT_BACKLOG.md)
- [Sprint 1 Backlog](BACKLOG/SPRINT_1_CUSTOMER_360_FOUNDATION.md)
- [Sprint 2 Backlog](BACKLOG/SPRINT_2_SEGMENTATION_INSIGHT.md)
- [Sprint 3 Backlog](BACKLOG/SPRINT_3_RECOMMENDATION_API.md)
- [Task Tracker](docs/Customer_Intelligence_Task_Tracker.xlsx)
